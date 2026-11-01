"""
Loader for FEMTIC observed-data files (``observe.dat``).

Self-contained on purpose (like ``femtic_vtk_loader``) so the ModEM ``.dat``
path your colleague maintains stays untouched. It produces the same
``MTDataset`` / ``StationData`` / ``FrequencyData`` / ``ComponentData`` objects
the ModEM reader produces, so all downstream plotting / analysis works unchanged.

FEMTIC ``observe.dat`` layout (per data-type block)::

    <TYPE>\t<n_sites>
    <site_id> <elem> <flag> <X_km> <Y_km>      # site header
    <n_freq>
    <freq> <data...> <errors...>               # one row per frequency
    ...                                         # repeated n_sites times

Conventions discovered from the bundled example (verified numerically):

- Column 1 of each data row is **frequency in Hz** (period = 1/f).
- Impedance (block ``MT``) is in SI ``(V/m)/(A/m)``; converted to the app's
  internal ``[mV/km]/[nT]`` by the factor ``1e6 / (mu0 * 1e9)`` (~795.77).
- Vertical transfer function (block ``VTF``) is dimensionless (no scaling).
- Site coordinates are already in the recentered model km frame. FEMTIC file
  axes follow the ModEM file convention: X = northing, Y = easting. They are
  converted back to the app's internal convention: x = easting, y = northing.

Each data row carries paired errors (one value repeated for the real and
imaginary parts of each complex component); a single error per component is
stored, matching ``ComponentData.error``.
"""

from __future__ import annotations

import logging
from typing import Dict, List, Optional, Tuple

from mtvis.mt_data_structures import (
    MU0,
    Component,
    ComponentData,
    FrequencyData,
    MTDataset,
    StationData,
)

logger = logging.getLogger(__name__)

# SI (V/m)/(A/m) -> internal [mV/km]/[nT].
_SI_TO_INTERNAL_IMPEDANCE = 1.0e6 / (MU0 * 1.0e9)

# Known data-type blocks and the ordered components carried by their data rows.
# Each entry is (component, n_real_imag_pairs already implied = 1). Order matches
# the FEMTIC column order: real, imag per component, followed by per-component
# errors (each error repeated for real & imag).
_MT_COMPONENTS = ("ZXX", "ZXY", "ZYX", "ZYY")
_VTF_COMPONENTS = ("TX", "TY")
_BLOCK_COMPONENTS = {
    "MT": _MT_COMPONENTS,
    "VTF": _VTF_COMPONENTS,
}
_IMPEDANCE_BLOCKS = {"MT"}

# Coordinate rounding (km) used to merge MT and VTF entries for the same site.
_COORD_KEY_DECIMALS = 4


def femtic_vtf_id_offset(mt_ids, vtf_ids) -> int:
    """Return what to subtract from a VTF site id to get the MT id of the same site.

    For sites that cannot be matched by coordinates (result CSVs, VTF-only sites).
    femticPy numbers sites from fixed block bases (MT 1001.., VTF 2001..) and
    skips the VTF ids of sites without tipper, so there the offset is the distance
    between the thousands bases (MT 1001..1119 + VTF 2004..2119 -> 1000).
    femtic_export numbers VTF right after MT (nMT+1..) in site order; there the
    first VTF id belongs to the first site, which is exact only when every MT site
    has tipper (observe.dat coordinates resolve the rest).
    """
    if not mt_ids or not vtf_ids:
        return 0

    def base(site_id: int) -> int:
        return (site_id - 1) // 1000 * 1000

    if base(min(vtf_ids)) > base(max(mt_ids)):
        return base(min(vtf_ids)) - base(min(mt_ids))
    return min(vtf_ids) - min(mt_ids)


def is_femtic_obs_content(content: str) -> bool:
    """
    Heuristic: a FEMTIC observe.dat starts with a data-type keyword block
    header like ``MT\\t18`` (alphabetic keyword + integer count), whereas a
    ModEM .dat starts with ``#`` comments / ``>`` headers / numeric rows.
    """
    for raw in content.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith(">"):
            return False
        parts = line.split()
        if len(parts) >= 2 and parts[0].isalpha():
            try:
                int(parts[1])
                return True
            except ValueError:
                return False
        return False
    return False


def _coord_key(x: float, y: float) -> Tuple[float, float]:
    return (round(x, _COORD_KEY_DECIMALS), round(y, _COORD_KEY_DECIMALS))


def load_femtic_obs_content(
    content: str,
    source_name: str = "observe.dat",
    units: str = "km",
    swap_xy_to_internal: bool = True,
) -> Optional[MTDataset]:
    """
    Parse FEMTIC observe.dat text into an ``MTDataset``.

    Returns ``None`` on a structural parse failure (mirrors the ModEM readers).
    """
    try:
        lines = [
            ln.strip()
            for ln in content.splitlines()
            if ln.strip() and not ln.strip().startswith("#")
        ]
        coord_scale = 1000.0 if units.lower() == "m" else 1.0

        stations: Dict[Tuple[float, float], StationData] = {}
        mt_site_ids: set[int] = set()
        vtf_site_ids: set[int] = set()
        vtf_site_ids_by_coord: Dict[Tuple[float, float], int] = {}
        station_records = []
        index = 0
        n_lines = len(lines)
        while index < n_lines:
            header = lines[index].split()
            index += 1
            if len(header) < 2 or not header[0].isalpha():
                # Not a block header we recognize; skip defensively.
                continue
            block_type = header[0].upper()
            n_sites = int(header[1])
            components = _BLOCK_COMPONENTS.get(block_type)

            for _ in range(n_sites):
                site_parts = lines[index].split()
                index += 1
                site_id = int(site_parts[0])
                # Header is "station_id ref_id [owner_type] X_km Y_km": the
                # optional owner_type column means the coordinates are always
                # the LAST two tokens (see femtic_export observe.dat writer).
                file_x = float(site_parts[-2]) * coord_scale
                file_y = float(site_parts[-1]) * coord_scale
                if swap_xy_to_internal:
                    x, y = file_y, file_x
                else:
                    x, y = file_x, file_y

                n_freq = int(lines[index].split()[0])
                index += 1
                data_rows = lines[index : index + n_freq]
                index += n_freq

                if components is None:
                    # Unknown data type: structurally skipped above, no parsing.
                    logger.info(
                        "FEMTIC obs %s: skipping unsupported block '%s'",
                        source_name,
                        block_type,
                    )
                    continue

                key = _coord_key(x, y)
                if block_type == "MT":
                    mt_site_ids.add(site_id)
                elif block_type == "VTF":
                    vtf_site_ids.add(site_id)
                    vtf_site_ids_by_coord[key] = site_id
                station = stations.get(key)
                if station is None:
                    station = StationData(
                        name=f"FEM{site_id}",
                        lat=0.0,
                        lon=0.0,
                        x=x,
                        y=y,
                        z=0.0,
                        source_name=source_name,
                    )
                    stations[key] = station

                station_records.append({
                    "femtic_id": site_id,
                    "station_type": block_type,
                    "ref_id": int(site_parts[1]),
                    "model_x_km": float(site_parts[-2]),
                    "model_y_km": float(site_parts[-1]),
                    "coordinate_key": key,
                })
                _ingest_rows(
                    station=station,
                    rows=data_rows,
                    components=components,
                    apply_impedance_scale=block_type in _IMPEDANCE_BLOCKS,
                )

        # VTF sites at the same coordinates as an MT site already carry its name;
        # name VTF-only sites by their MT-equivalent id unless that name is taken.
        vtf_offset = femtic_vtf_id_offset(mt_site_ids, vtf_site_ids)
        taken = {station.name for station in stations.values()}
        for key, vtf_site_id in vtf_site_ids_by_coord.items():
            station = stations[key]
            mt_name = f"FEM{vtf_site_id - vtf_offset}"
            if station.name == f"FEM{vtf_site_id}" and mt_name not in taken:
                taken.add(mt_name)
                station.name = mt_name

        dataset = MTDataset(stations=list(stations.values()))
        station_indices = {id(station): index for index, station in enumerate(dataset.stations)}
        dataset.metadata["femtic_station_records"] = [
            {**{name: value for name, value in record.items() if name != "coordinate_key"},
             "station_index": station_indices[id(stations[record["coordinate_key"]])]}
            for record in station_records
        ]
        # VTF id -> station name: lets result CSVs (ids only) put tipper on the
        # same stations (see femtic_csv_loader.with_coordinates_by_name).
        dataset.metadata["femtic_vtf_site_names"] = {
            vtf_site_id: stations[key].name
            for key, vtf_site_id in vtf_site_ids_by_coord.items()
        }
        dataset.metadata["source_format"] = "FEMTIC_observe"
        dataset.metadata["impedance_units_internal"] = "[mV/km]/[nT]"
        dataset.metadata["frequency_column"] = "Hz (period = 1/f)"
        logger.info(
            "FEMTIC obs %s: loaded %d sites", source_name, len(dataset.stations)
        )
        return dataset
    except (ValueError, IndexError):
        logger.exception("Failed to parse FEMTIC observe.dat: %s", source_name)
        return None


def _ingest_rows(
    station: StationData,
    rows: List[str],
    components: Tuple[str, ...],
    apply_impedance_scale: bool,
) -> None:
    n_comp = len(components)
    scale = _SI_TO_INTERNAL_IMPEDANCE if apply_impedance_scale else 1.0
    for row in rows:
        tokens = row.split()
        # Expected: freq + 2*n_comp (re/im) + n_comp errors (each repeated twice).
        if len(tokens) < 1 + 3 * n_comp:
            continue
        freq = float(tokens[0])
        if freq <= 0.0:
            continue
        period = 1.0 / freq

        freq_data = next(
            (fd for fd in station.frequencies if abs(fd.period - period) < 1e-9 * period),
            None,
        )
        if freq_data is None:
            freq_data = FrequencyData(period=period)
            station.frequencies.append(freq_data)

        data = tokens[1 : 1 + 2 * n_comp]
        # Errors are paired (re/im share a value); take every other one.
        errs = tokens[1 + 2 * n_comp :]
        for c, name in enumerate(components):
            if float(errs[2 * c]) < 0.0:
                continue
            real = float(data[2 * c]) * scale
            # FEMTIC stores data in the e^{-iwt} ("-") wave-sign convention
            # (see femtic_export._convert_complex_for_femtic), while the app's
            # internal convention is "+". Flip the imaginary part on read so
            # phases/tipper signs match ModEM-loaded data and round-trip.
            imag = -float(data[2 * c + 1]) * scale
            error = float(errs[2 * c]) * scale if len(errs) > 2 * c else 0.0
            comp = ComponentData(
                period=period,
                component=Component(name),
                real=real,
                imag=imag,
                error=error,
            )
            _assign_component(freq_data, comp)


def _assign_component(freq_data: FrequencyData, comp: ComponentData) -> None:
    setattr(freq_data, comp.component.value.lower(), comp)


def load_femtic_obs_file(path: str, units: str = "km") -> Optional[MTDataset]:
    """Read a FEMTIC observe.dat from disk. Returns ``None`` on I/O error."""
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as file:
            content = file.read()
    except OSError:
        logger.exception("Failed to load FEMTIC observe.dat file: %s", path)
        return None
    return load_femtic_obs_content(content=content, source_name=path, units=units)
