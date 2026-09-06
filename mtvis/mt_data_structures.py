from dataclasses import dataclass, field
from typing import Iterable, List, Dict, Optional
import numpy as np
from enum import Enum
import math

MU0 = 4 * math.pi * (10**-7)
EB_MV_KM_PER_NT_TO_EB_V_M_PER_T = 1_000.0


class Component(Enum):
    ZXX = "ZXX"
    ZXY = "ZXY"
    ZYX = "ZYX"
    ZYY = "ZYY"
    TX = "TX"
    TY = "TY"
    MXX = "MXX"
    MXY = "MXY"
    MYX = "MYX"
    MYY = "MYY"


COMPONENT_DISPLAY_ORDER = (
    "ZXX",
    "ZXY",
    "ZYX",
    "ZYY",
    "TX",
    "TY",
    "MXX",
    "MXY",
    "MYX",
    "MYY",
)


def ordered_component_names(names: Iterable[str]) -> List[str]:
    """Sort component labels by MT relevance in the UI/export summaries."""
    order = {name: index for index, name in enumerate(COMPONENT_DISPLAY_ORDER)}
    unique_names = {str(name) for name in names if str(name).strip()}
    return sorted(unique_names, key=lambda name: (order.get(name, len(order)), name))


def apparent_resistivity_from_component(component: "ComponentData | None") -> Optional[float]:
    """
    Apparent resistivity for impedance stored internally in [mV/km]/[nT].
    """
    if component is None:
        return None
    try:
        period = float(component.period)
        magnitude = float(component.magnitude)
    except (TypeError, ValueError):
        return None
    if not np.isfinite(period) or period <= 0.0:
        return None
    if not np.isfinite(magnitude):
        return None
    return float(0.2 * period * (magnitude**2))


def effective_apparent_resistivity(freq: "FrequencyData") -> Optional[float]:
    """
    Effective apparent resistivity using Zeff^2 = |det(Z)| for internal
    impedance units [mV/km]/[nT].
    """
    if freq.zxx is None or freq.zxy is None or freq.zyx is None or freq.zyy is None:
        return None
    try:
        period = float(freq.period)
    except (TypeError, ValueError):
        return None
    if not np.isfinite(period) or period <= 0.0:
        return None
    try:
        det_z = (
            freq.zxx.complex_value * freq.zyy.complex_value
            - freq.zxy.complex_value * freq.zyx.complex_value
        )
    except (TypeError, ValueError):
        return None
    det_abs = abs(det_z)
    if not np.isfinite(det_abs):
        return None
    return float(0.2 * period * det_abs)


@dataclass
class ComponentData:
    """Data for one period/component."""

    period: float
    component: Component
    real: float
    imag: float
    error: float

    @property
    def complex_value(self) -> complex:
        """Return complex value."""
        return complex(self.real, self.imag)

    @property
    def magnitude(self) -> float:
        """Magnitude."""
        return abs(self.complex_value)

    @property
    def phase(self) -> float:
        """Phase in degrees."""
        return np.angle(self.complex_value, deg=True)

    @property
    def omega(self) -> float:
        """Angular frequency."""
        return (1 / self.period) * 2 * math.pi


@dataclass
class FrequencyData:
    """All components for one period."""

    period: float
    zxx: Optional[ComponentData] = None
    zxy: Optional[ComponentData] = None
    zyx: Optional[ComponentData] = None
    zyy: Optional[ComponentData] = None
    tx: Optional[ComponentData] = None
    ty: Optional[ComponentData] = None
    mxx: Optional[ComponentData] = None
    mxy: Optional[ComponentData] = None
    myx: Optional[ComponentData] = None
    myy: Optional[ComponentData] = None

    @property
    def frequency(self) -> float:
        """Frequency in Hz."""
        return 1.0 / self.period if self.period > 0 else 0.0

    def get_component(self, component: Component) -> Optional[ComponentData]:
        """Get a component by enum key."""
        component_map = {
            Component.ZXX: self.zxx,
            Component.ZXY: self.zxy,
            Component.ZYX: self.zyx,
            Component.ZYY: self.zyy,
            Component.TX: self.tx,
            Component.TY: self.ty,
            Component.MXX: self.mxx,
            Component.MXY: self.mxy,
            Component.MYX: self.myx,
            Component.MYY: self.myy,
        }
        return component_map.get(component)


@dataclass
class StationData:
    """Data for one MT station."""

    name: str
    lat: float
    lon: float
    x: float
    y: float
    z: float
    source_name: str = ""
    remote_name: str = ""
    remote_lat: Optional[float] = None
    remote_lon: Optional[float] = None
    remote_elevation: Optional[float] = None
    frequencies: List[FrequencyData] = field(default_factory=list)
    # Cached summary/curves persisted via Dash Store for fast UI redraw.
    stored_n_freq: float = 0.0
    stored_n_components: float = 0.0
    stored_component_labels: str = "none"
    stored_rho_xy_periods: List[float] = field(default_factory=list)
    stored_rho_xy_values: List[float] = field(default_factory=list)
    stored_rho_yx_periods: List[float] = field(default_factory=list)
    stored_rho_yx_values: List[float] = field(default_factory=list)
    stored_rho_eff_periods: List[float] = field(default_factory=list)
    stored_rho_eff_values: List[float] = field(default_factory=list)

    def __post_init__(self):
        """Sort entries by period."""
        self.frequencies.sort(key=lambda f: f.period)

    @property
    def periods(self) -> np.ndarray:
        """All station periods."""
        return sorted(np.array([f.period for f in self.frequencies]))

    @property
    def coordinates(self) -> tuple:
        """Station coordinates (x, y, z)."""
        return (self.x, self.y, self.z)

    def get_component_data(self, component: Component) -> List[ComponentData]:
        """Get all data values for a component."""
        return sorted(
            [
                f.get_component(component)
                for f in self.frequencies
                if f.get_component(component) is not None
            ],
            key=lambda item: item.period,
        )

    def get_rho_xy(self, is_log: bool) -> List[float]:
        """Get RhoXY."""
        Zxy = self.get_component_data(Component.ZXY)
        if is_log:
            return [math.log10(rho_val) for v in Zxy if (rho_val := apparent_resistivity_from_component(v)) is not None and rho_val > 0.0]
        else:
            return [rho_val for v in Zxy if (rho_val := apparent_resistivity_from_component(v)) is not None]

    def get_rho_yx(self, is_log: bool) -> List[float]:
        """Get RhoYX."""
        Zyx = self.get_component_data(Component.ZYX)
        if is_log:
            return [math.log10(rho_val) for v in Zyx if (rho_val := apparent_resistivity_from_component(v)) is not None and rho_val > 0.0]
        else:
            return [rho_val for v in Zyx if (rho_val := apparent_resistivity_from_component(v)) is not None]

    def get_phase_xy(self) -> List[float]:
        """Get PhaseXY."""
        Zxy = self.get_component_data(Component.ZXY)
        return [v.phase if (0 <= v.phase <= 90) else (v.phase + 180) for v in Zxy]

    def get_phase_yx(self) -> List[float]:
        """Get PhaseYX."""
        Zyx = self.get_component_data(Component.ZYX)
        return [v.phase if (0 <= v.phase <= 90) else (v.phase + 180) for v in Zyx]


@dataclass
class MTDataset:
    """Full MT dataset."""

    stations: List[StationData] = field(default_factory=list)
    metadata: Dict[str, str] = field(default_factory=dict)

    def __post_init__(self):
        """Sort stations by X."""
        self.stations.sort(key=lambda s: s.x)

    @property
    def station_names(self) -> List[str]:
        """All station names."""
        return [s.name for s in self.stations]

    @property
    def coordinates(self) -> np.ndarray:
        """Station coordinates as numpy array."""
        return np.array([s.coordinates for s in self.stations])

    def get_station(self, name: str) -> Optional[StationData]:
        """Get station by name."""
        for station in self.stations:
            if station.name == name:
                return station
        return None

    def get_stations_in_bounds(
        self, x_min: float, x_max: float, y_min: float, y_max: float
    ) -> List[StationData]:
        """Get stations in axis-aligned bounds."""
        return [
            s for s in self.stations if x_min <= s.x <= x_max and y_min <= s.y <= y_max
        ]

