from __future__ import annotations

import numpy as np

from transform_pipeline.core.models import (
    MultiDetectorReconstructionResult,
    MultiDetectorRegistrationResult,
)
from transform_pipeline.transforms.registration import (
    apply_subpixel_registration,
    measure_subpixel_shifts,
)

VALID_COMBINATION_MODES = ("none", "sum", "mean")


def combine_registered_detectors(
    cubes: np.ndarray,
    validity_masks: np.ndarray,
    mode: str,
) -> tuple[np.ndarray | None, np.ndarray | None, np.ndarray | None]:
    """Fuse detectors only after each detector has been independently registered."""
    if mode not in VALID_COMBINATION_MODES:
        raise ValueError(
            f"Unsupported detector combination mode {mode!r}; "
            f"choose from {VALID_COMBINATION_MODES}."
        )
    if mode == "none":
        return None, None, None

    cubes = np.asarray(cubes, dtype=np.float32)
    masks = np.asarray(validity_masks, dtype=bool)
    if cubes.ndim != 4:
        raise ValueError("cubes must have shape (detector, y, x, channel).")
    if masks.shape != cubes.shape[:3]:
        raise ValueError("validity_masks must match (detector, y, x).")

    combined_mask = np.all(masks, axis=0)
    if mode == "sum":
        combined_cube = np.nansum(cubes, axis=0, dtype=np.float64).astype(np.float32)
    else:
        combined_cube = np.nanmean(cubes, axis=0, dtype=np.float64).astype(np.float32)
    combined_cube[~combined_mask] = np.nan

    combined_total = np.nansum(
        combined_cube,
        axis=2,
        dtype=np.float64,
    ).astype(np.float32)
    combined_total[~combined_mask] = np.nan
    return combined_cube, combined_total, combined_mask


def register_detectors(
    reconstruction: MultiDetectorReconstructionResult,
    combination_mode: str = "sum",
    registration_edge_margin: int | None = None,
) -> MultiDetectorRegistrationResult:
    """Measure and apply an independent subpixel profile for each detector.

    ``registration_edge_margin`` is forwarded to the row-shift estimator. When
    omitted, the estimator's established default is preserved for normal-size
    scans. Small-raster callers, such as the XANES stack pipeline, may supply a
    smaller validated margin explicitly.
    """
    registered_cubes: list[np.ndarray] = []
    registered_totals: list[np.ndarray] = []
    masks: list[np.ndarray] = []
    shifts_by_detector = {}

    if not (
        len(reconstruction.detector_ids)
        == len(reconstruction.cubes)
        == len(reconstruction.total_counts)
    ):
        raise ValueError("Detector IDs, cubes, and total-count images must match.")

    for detector_id, detector_cube, detector_total in zip(
        reconstruction.detector_ids,
        reconstruction.cubes,
        reconstruction.total_counts,
        strict=True,
    ):
        measurement_kwargs = {}
        if registration_edge_margin is not None:
            if registration_edge_margin < 0:
                raise ValueError("registration_edge_margin must be nonnegative.")
            measurement_kwargs["edge_margin"] = registration_edge_margin
        detector_shifts = measure_subpixel_shifts(
            detector_total,
            **measurement_kwargs,
        )
        registered = apply_subpixel_registration(detector_cube, detector_shifts)
        shifts_by_detector[detector_id] = detector_shifts
        registered_cubes.append(registered.cube)
        registered_totals.append(registered.total_counts)
        masks.append(registered.validity_mask)

    cube_stack = np.stack(registered_cubes, axis=0)
    total_stack = np.stack(registered_totals, axis=0)
    mask_stack = np.stack(masks, axis=0)
    combined_cube, combined_total, combined_mask = combine_registered_detectors(
        cube_stack,
        mask_stack,
        combination_mode,
    )

    return MultiDetectorRegistrationResult(
        detector_ids=reconstruction.detector_ids,
        cubes=cube_stack,
        total_counts=total_stack,
        validity_masks=mask_stack,
        shifts_by_detector=shifts_by_detector,
        combined_cube=combined_cube,
        combined_total_counts=combined_total,
        combined_validity_mask=combined_mask,
        combination_mode=combination_mode,
    )
