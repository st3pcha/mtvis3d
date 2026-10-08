"""Direction of a section profile for the end labels (e.g. "ЮЗ" ... "СВ").

Coordinates are internal: x - east, y - north (files are swapped on load
according to the X-axis setting). The direction follows the chainage, i.e.
from the first profile point to the last, as the section is drawn left to right.
"""

from dataclasses import dataclass

import numpy as np

COMPASS_POINTS_RU = ("С", "СВ", "В", "ЮВ", "Ю", "ЮЗ", "З", "СЗ")
# Projected span / path length below which the profile is too bent for labels
# (a straight line gives 1, an L of equal arms about 0.7, a U shape about 0.3).
MIN_STRAIGHTNESS = 0.6
_RESAMPLE_COUNT = 201
_IRLS_ITERATIONS = 20
_TUKEY_C = 4.685
_LMEDS_POINTS = 40  # Candidate lines through pairs of up to this many points.


@dataclass(frozen=True)
class ProfileDirection:
    azimuth_deg: float  # Clockwise from north, of the start -> end direction.
    straightness: float
    start_label: str
    end_label: str

    @property
    def reliable(self) -> bool:
        return self.straightness >= MIN_STRAIGHTNESS


def _resample_by_length(points: np.ndarray, count: int) -> np.ndarray:
    steps = np.linalg.norm(np.diff(points, axis=0), axis=1)
    chainage = np.concatenate(([0.0], np.cumsum(steps)))
    targets = np.linspace(0.0, chainage[-1], count)
    return np.column_stack(
        (np.interp(targets, chainage, points[:, 0]), np.interp(targets, chainage, points[:, 1]))
    )


def _principal_direction(samples: np.ndarray, weights: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    center = np.average(samples, axis=0, weights=weights)
    centered = samples - center
    covariance = (centered * weights[:, None]).T @ centered
    eigenvalues, eigenvectors = np.linalg.eigh(covariance)
    return center, eigenvectors[:, int(np.argmax(eigenvalues))]


def _least_median_line(samples: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Line through two of the points with the least median squared residual.

    A start that holds with up to half of the points off the line: a plain least
    squares start is already tilted by one far station and IRLS keeps it.
    """
    candidates = samples[np.unique(np.linspace(0, len(samples) - 1, _LMEDS_POINTS).astype(int))]
    first, second = np.triu_indices(len(candidates), k=1)
    directions = candidates[second] - candidates[first]
    lengths = np.linalg.norm(directions, axis=1)
    keep = lengths > 0.0
    if not np.any(keep):
        return samples[0], np.array([1.0, 0.0])
    directions = directions[keep] / lengths[keep, None]
    origins = candidates[first[keep]]
    normals = np.column_stack((-directions[:, 1], directions[:, 0]))
    # residuals[i, j]: distance of sample j to candidate line i.
    residuals = np.einsum("ik,ijk->ij", normals, samples[None, :, :] - origins[:, None, :])
    best = int(np.argmin(np.median(residuals**2, axis=1)))
    return origins[best], directions[best]


def _robust_line_direction(samples: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Total least squares line with Tukey biweights (IRLS): direction, weights.

    For a drawn path the samples are spread evenly along it, so a short bent end
    is a minority of far-off samples and gets zero weight instead of tilting the line.
    """
    weights = np.ones(len(samples))
    center, direction = _least_median_line(samples)
    normal = np.array([-direction[1], direction[0]])
    for _ in range(_IRLS_ITERATIONS):
        residuals = (samples - center) @ normal
        scale = 1.4826 * np.median(np.abs(residuals - np.median(residuals)))
        if scale <= 1e-12 * max(np.ptp(samples), 1.0):
            break
        ratio = residuals / (_TUKEY_C * scale)
        weights = np.where(np.abs(ratio) < 1.0, (1.0 - ratio**2) ** 2, 0.0)
        if weights.sum() <= 0.0:
            break
        center, new_direction = _principal_direction(samples, weights)
        normal = np.array([-new_direction[1], new_direction[0]])
        converged = abs(float(new_direction @ direction)) > 1.0 - 1e-12
        direction = new_direction
        if converged:
            break
    return direction, weights


def compass_label(azimuth_deg: float, compass_points=COMPASS_POINTS_RU) -> str:
    return compass_points[int(((azimuth_deg % 360.0) + 22.5) // 45.0) % 8]


def estimate_profile_direction(
    points, compass_points=COMPASS_POINTS_RU, *, is_path: bool = True
) -> ProfileDirection | None:
    """Direction of a drawn profile polyline, or of stations in profile order.

    ``is_path=False`` (stations of the automatic profile) weights every station
    once: a single off-line station would otherwise dominate through its long jump.
    """
    path = np.asarray(points, dtype=float).reshape(-1, 2)
    path = path[np.all(np.isfinite(path), axis=1)]
    if len(path) < 2:
        return None
    path = path[np.concatenate(([True], np.any(np.diff(path, axis=0) != 0.0, axis=1)))]
    if len(path) < 2:
        return None

    samples = _resample_by_length(path, _RESAMPLE_COUNT) if is_path else path
    direction, weights = _robust_line_direction(samples)
    # Point the line from the start of the profile to its end.
    progress = (samples - samples[0]) @ direction
    if np.average(progress, weights=np.linspace(0.0, 1.0, len(progress))) < 0.0:
        direction = -direction
        progress = -progress
    if is_path:
        path_length = float(np.sum(np.linalg.norm(np.diff(path, axis=0), axis=1)))
        straightness = float(np.ptp(progress) / path_length) if path_length > 0.0 else 0.0
    else:
        # Share of stations that follow the fitted line.
        straightness = float(np.mean(weights > 0.0))

    azimuth = float(np.degrees(np.arctan2(direction[0], direction[1])) % 360.0)
    return ProfileDirection(
        azimuth_deg=azimuth,
        straightness=straightness,
        start_label=compass_label(azimuth + 180.0, compass_points),
        end_label=compass_label(azimuth, compass_points),
    )


def profile_end_labels(
    points,
    *,
    show: bool = True,
    left_override: str | None = None,
    right_override: str | None = None,
    compass_points=COMPASS_POINTS_RU,
    is_path: bool = True,
) -> tuple[str, str] | None:
    """Labels for the left and right section ends, or None to show nothing.

    A filled override replaces the automatic label at its end; the automatic
    labels are dropped when the profile is too bent to have one direction.
    """
    if not show:
        return None
    left = (left_override or "").strip()
    right = (right_override or "").strip()
    if not (left and right):
        direction = estimate_profile_direction(points, compass_points, is_path=is_path)
        if direction is None or not direction.reliable:
            return (left, right) if (left or right) else None
        left = left or direction.start_label
        right = right or direction.end_label
    return left, right
