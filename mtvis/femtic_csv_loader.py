"""
Loader for FEMTIC per-frequency result CSV files (``result_N_iterM.csv``).

Each CSV holds the data fit for ONE frequency, in two blocks:

    MT,
    StaID, Freq[Hz], Re(Zxx)_Cal..Im(Zyy)_Cal, ..._Res, ..._Obs, ..._SD
    <rows>
    VTF,
    StaID, Freq[Hz], Re(Tzx)_Cal..Im(Tzy)_Cal, ..._Res, ..._Obs, ..._SD
    <rows>

A site's full sounding is assembled by aggregating all per-frequency files.
The reader builds an ``MTDataset`` from either the calculated (``_Cal``) or
observed (``_Obs``) columns, reusing the FEMTIC unit conventions verified for
``observe.dat`` (impedance in SI -> internal [mV/km]/[nT] via the 795.77 scale;
tipper dimensionless; imaginary sign flipped from FEMTIC "-" to internal "+").

Sites are identified only by integer ``StaID`` (no names in FEMTIC output),
in separate MT and VTF id blocks (see ``femtic_vtf_id_offset``). Stations are
named ``FEM<id>`` (id = the MT-equivalent index) so they match the
``observe.dat`` reader's naming, allowing coordinates to be merged across the
two by station name. Once ``observe.dat`` is loaded, its coordinate-based VTF id
-> station map replaces the id arithmetic (``with_coordinates_by_name``).
"""

from __future__ import annotations

import dataclasses
import logging
from typing import Dict, List, Optional, Tuple

from mtvis.femtic_obs_loader import _SI_TO_INTERNAL_IMPEDANCE, femtic_vtf_id_offset
from mtvis.mt_data_structures import (
    Component,
    ComponentData,
    FrequencyData,
    MTDataset,
    StationData,
)

logger = logging.getLogger(__name__)

# Block -> (components, calc_offset, obs_offset, sd_offset, apply_impedance_scale)
# Offsets are absolute 0-based column indices of each group's first real part
# (col 0 = StaID, col 1 = Freq, so the first _Cal value sits at column 2).
_MT_LAYOUT = (("ZXX", "ZXY", "ZYX", "ZYY"), 2, 18, 26, True)
_VTF_LAYOUT = (("TX", "TY"), 2, 10, 14, False)
_BLOCK_LAYOUT = {"MT": _MT_LAYOUT, "VTF": _VTF_LAYOUT}


def is_femtic_result_csv(text: str) -> bool:
    """Detect a FEMTIC result CSV by its block keyword + calculated columns."""
    saw_block = False
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        first = line.split(",", 1)[0].strip().upper()
        if first in ("MT", "VTF"):
            saw_block = True
            continue
        if saw_block and "_Cal" in raw and "Freq" in raw:
            return True
        if saw_block:
            # First non-keyword line after a block header should be the column
            # header; if it isn't the expected one, this isn't a result CSV.
            return "_Cal" in raw
    return False


def _assign_component(freq_data: FrequencyData, comp: ComponentData) -> None:
    setattr(freq_data, comp.component.value.lower(), comp)


def load_femtic_result_csvs(
    texts: List[str],
    *,
    which: str = "cal",
    source_name: str = "result_csv",
) -> Optional[MTDataset]:
    """
    Aggregate FEMTIC per-frequency result CSVs into one ``MTDataset``.

    ``which`` selects which columns to read: ``"cal"`` (calculated / model
    response) or ``"obs"`` (observed). Coordinates are left at 0 (CSV has none);
    merge them from an ``observe.dat`` dataset via :func:`with_coordinates_by_name`.
    """
    if which not in ("cal", "obs"):
        raise ValueError("which must be 'cal' or 'obs'")

    stations: Dict[int, StationData] = {}
    mt_ids: set[int] = set()
    vtf_ids: set[int] = set()
    # Collect rows first so we can resolve the MT/VTF id offset before keying.
    rows: List[Tuple[str, int, float, List[str]]] = []  # (block, staid, freq, parts)

    for text in texts:
        current_block: Optional[str] = None
        for raw in text.splitlines():
            line = raw.strip()
            if not line:
                continue
            parts = [p.strip() for p in raw.split(",")]
            head = parts[0].upper()
            if head in _BLOCK_LAYOUT:
                current_block = head
                continue
            if current_block is None:
                continue
            try:
                staid = int(parts[0])
                freq = float(parts[1])
            except (ValueError, IndexError):
                continue  # header or stray line
            rows.append((current_block, staid, freq, parts))
            (mt_ids if current_block == "MT" else vtf_ids).add(staid)

    if not rows:
        logger.warning("FEMTIC result CSV %s: no data rows parsed", source_name)
        return None

    vtf_offset = femtic_vtf_id_offset(mt_ids, vtf_ids)

    def site_key(block: str, staid: int) -> int:
        return staid - vtf_offset if block == "VTF" else staid

    for block, staid, freq, parts in rows:
        if freq <= 0.0:
            continue
        period = 1.0 / freq
        key = site_key(block, staid)
        station = stations.get(key)
        if station is None:
            station = StationData(
                name=f"FEM{key}", lat=0.0, lon=0.0, x=0.0, y=0.0, z=0.0,
                source_name=source_name,
            )
            stations[key] = station

        freq_data = next(
            (fd for fd in station.frequencies if abs(fd.period - period) < 1e-9 * period),
            None,
        )
        if freq_data is None:
            freq_data = FrequencyData(period=period)
            station.frequencies.append(freq_data)

        components, cal_off, obs_off, sd_off, is_impedance = _BLOCK_LAYOUT[block]
        base = cal_off if which == "cal" else obs_off
        sd_base = sd_off
        scale = _SI_TO_INTERNAL_IMPEDANCE if is_impedance else 1.0
        try:
            for c, name in enumerate(components):
                # FEMTIC masks an observed component with SD = -1 (placeholder
                # values); the model response there is real but has no error.
                error = float(parts[sd_base + 2 * c]) * scale
                if error < 0.0:
                    if which == "obs":
                        continue
                    error = 0.0
                real = float(parts[base + 2 * c]) * scale
                # FEMTIC "-" wave sign -> internal "+": flip imaginary part.
                imag = -float(parts[base + 2 * c + 1]) * scale
                _assign_component(
                    freq_data,
                    ComponentData(period=period, component=Component(name),
                                  real=real, imag=imag, error=error),
                )
        except (ValueError, IndexError):
            continue

    dataset = MTDataset(stations=list(stations.values()))
    dataset.metadata["source_format"] = "FEMTIC_result_csv"
    dataset.metadata["femtic_value"] = which
    dataset.metadata["femtic_vtf_site_names"] = {
        vtf_id: f"FEM{vtf_id - vtf_offset}" for vtf_id in sorted(vtf_ids)
    }
    dataset.metadata["impedance_units_internal"] = "[mV/km]/[nT]"
    logger.info(
        "FEMTIC result CSV %s: %d sites from %d files (%s)",
        source_name, len(dataset.stations), len(texts), which,
    )
    return dataset


_FREQUENCY_COMPONENTS = tuple(f.name for f in dataclasses.fields(FrequencyData) if f.name != "period")


def _with_vtf_site_names(target: MTDataset, vtf_names: dict) -> MTDataset:
    """Move tipper in *target* to the stations *vtf_names* gives its VTF ids.

    Both datasets keep a ``femtic_vtf_site_names`` map (VTF id -> station name);
    *target* is not modified.
    """
    current = target.metadata.get("femtic_vtf_site_names") or {}
    wanted = {vtf_id: vtf_names.get(vtf_id, name) for vtf_id, name in current.items()}
    if wanted == current:
        return target

    vtf_id_by_name = {name: vtf_id for vtf_id, name in current.items()}
    tipper: Dict[int, list] = {}
    stations: Dict[str, StationData] = {}
    for st in target.stations:
        vtf_id = vtf_id_by_name.get(st.name)
        frequencies = []
        for fd in st.frequencies:
            if vtf_id is not None and (fd.tx is not None or fd.ty is not None):
                tipper.setdefault(vtf_id, []).append((fd.period, fd.tx, fd.ty))
            fd = dataclasses.replace(fd, tx=None, ty=None)
            if any(getattr(fd, name) is not None for name in _FREQUENCY_COMPONENTS):
                frequencies.append(fd)
        if frequencies:
            stations[st.name] = dataclasses.replace(st, frequencies=frequencies)

    for vtf_id, rows in tipper.items():
        name = wanted[vtf_id]
        station = stations.get(name)
        if station is None:
            station = StationData(
                name=name, lat=0.0, lon=0.0, x=0.0, y=0.0, z=0.0,
                source_name=target.stations[0].source_name,
            )
            stations[name] = station
        for period, tx, ty in rows:
            fd = next(
                (f for f in station.frequencies if abs(f.period - period) < 1e-9 * period),
                None,
            )
            if fd is None:
                fd = FrequencyData(period=period)
                station.frequencies.append(fd)
            fd.tx, fd.ty = tx, ty
        station.frequencies.sort(key=lambda f: f.period)

    result = MTDataset(metadata=dict(target.metadata))
    result.metadata["femtic_vtf_site_names"] = wanted
    result.stations = list(stations.values())
    return result


def with_coordinates_by_name(target: MTDataset, source: Optional[MTDataset]) -> MTDataset:
    """Return a copy of *target* with x/y/z taken from *source* stations of the same name.

    Gives CSV-derived datasets (which have no coordinates) the coordinates of the
    loaded ``observe.dat``. Stations without a match get NaN (no coordinates), so
    coordinates from a previous source never survive. When *source* is an
    ``observe.dat`` with tipper, the tipper is first moved to the stations it
    assigns the VTF ids to (matched by coordinates, unlike the CSV id arithmetic).
    *target* is not modified; station data other than coordinates is shared.
    """
    vtf_names = source.metadata.get("femtic_vtf_site_names") if source is not None else None
    if vtf_names:
        target = _with_vtf_site_names(target, vtf_names)
    coords_by_name = {s.name: s for s in source.stations} if source is not None else {}
    nan = float("nan")
    stations = []
    for st in target.stations:
        match = coords_by_name.get(st.name)
        x, y, z = (match.x, match.y, match.z) if match is not None else (nan, nan, nan)
        stations.append(dataclasses.replace(st, x=x, y=y, z=z))
    result = MTDataset(metadata=dict(target.metadata))
    # Assigned after construction to keep the station order (no sort by NaN x).
    result.stations = stations
    return result
