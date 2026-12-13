from __future__ import annotations

import json
import shutil
import tempfile
from pathlib import Path

import numpy as np
import xarray as xr

from transform_pipeline.xanes.normalization_diagnostics import (
    SELECTED_POST_EDGE,
    SELECTED_PRE_EDGE,
    evaluate_candidate,
)


def derive_normalized_xanes(
    source_store: Path,
    output_store: Path | None = None,
    overwrite: bool = False,
) -> dict:
    source_store = Path(source_store).resolve()
    output_store = Path(
        output_store or source_store.parent / "sdd3_primary_peak_normalized.zarr"
    ).resolve()

    if (
        source_store == output_store
        or source_store in output_store.parents
        or output_store in source_store.parents
    ):
        raise ValueError("Source and output stores must not overlap.")

    if output_store.exists():
        if not overwrite:
            raise FileExistsError(f"Output exists: {output_store}. Use --overwrite.")

    source = xr.open_zarr(str(source_store), consolidated=True, chunks=None)
    try:
        energy = np.asarray(source.incident_energy.values, dtype=np.float64)
        counts = np.asarray(
            source.sdd3_primary_peak_counts.values,
            dtype=np.float64,
        )
        validity = np.asarray(source.sdd3_validity_mask.values, dtype=bool)
        x = np.asarray(source.x.values)
        y = np.asarray(source.y.values)
        ring_current = np.asarray(source.ring_current.values, dtype=np.float64)
    finally:
        source.close()

    record, arrays = evaluate_candidate(
        energy,
        counts,
        validity,
        SELECTED_PRE_EDGE,
        SELECTED_POST_EDGE,
    )
    quality_mask = arrays["quality_mask"]

    output = xr.Dataset(
        data_vars={
            "sdd3_primary_peak_normalized": (
                ("incident_energy", "y", "x"),
                arrays["normalized"].astype(np.float32),
            ),
            "baseline_edge_jump": (
                ("y", "x"),
                arrays["edge_jump"],
            ),
            "normalization_quality_mask": (
                ("y", "x"),
                quality_mask,
            ),
            "pre_edge_fit_rms": (
                ("y", "x"),
                arrays["pre_fit_rms"],
            ),
            "post_edge_fit_rms": (
                ("y", "x"),
                arrays["post_fit_rms"],
            ),
            "sdd3_validity_mask": (
                ("incident_energy", "y", "x"),
                validity,
            ),
            "ring_current": (
                ("incident_energy",),
                ring_current,
            ),
        },
        coords={
            "incident_energy": (
                "incident_energy",
                energy,
                {"units": "eV", "long_name": "incident photon energy"},
            ),
            "y": ("y", y, {"long_name": "local scan Y coordinate"}),
            "x": ("x", x, {"long_name": "local scan X coordinate"}),
        },
        attrs={
            "title": "Baseline-normalized SDD3 primary-peak XANES cube",
            "source_store": str(source_store),
            "normalization_status": "selected empirical baseline normalization",
            "pre_edge_window_ev": (
                f"{SELECTED_PRE_EDGE.minimum_ev:.0f}-{SELECTED_PRE_EDGE.maximum_ev:.0f}"
            ),
            "post_edge_window_ev": (
                f"{SELECTED_POST_EDGE.minimum_ev:.0f}-{SELECTED_POST_EDGE.maximum_ev:.0f}"
            ),
            "peak_region_protected": "283-290 eV",
            "reference_energy_ev": 300.0,
            "normalization_formula": (
                "(primary_peak_counts - pixel_pre_edge_baseline)"
                " / (pixel_post_edge_baseline - pixel_pre_edge_baseline)"
            ),
            "i0_normalization": "none",
            "smoothing": "none",
            "background_subtraction": "none",
            "ring_current_used_as_i0": False,
            "candidate_status": "empirical diagnostic selection",
        },
    )

    output_store.parent.mkdir(parents=True, exist_ok=True)

    encoding = {
        "sdd3_primary_peak_normalized": {
            "chunks": (min(16, len(energy)), min(24, len(y)), min(24, len(x)))
        },
        "baseline_edge_jump": {"chunks": (min(24, len(y)), min(24, len(x)))},
        "normalization_quality_mask": {"chunks": (min(24, len(y)), min(24, len(x)))},
        "pre_edge_fit_rms": {"chunks": (min(24, len(y)), min(24, len(x)))},
        "post_edge_fit_rms": {"chunks": (min(24, len(y)), min(24, len(x)))},
    }
    with tempfile.TemporaryDirectory(
        prefix="normalization_", dir=output_store.parent
    ) as temporary_directory:
        temporary_store = Path(temporary_directory) / output_store.name
        output.to_zarr(
            str(temporary_store),
            mode="w",
            consolidated=True,
            zarr_format=2,
            encoding=encoding,
        )
        check = xr.open_zarr(str(temporary_store), consolidated=True, chunks=None)
        try:
            if dict(check.sizes) != dict(output.sizes):
                raise ValueError(
                    "Derived normalized Zarr round-trip dimension mismatch."
                )
        finally:
            check.close()
        if output_store.exists():
            shutil.rmtree(output_store)
        temporary_store.replace(output_store)

    manifest = {
        "source_store": str(source_store),
        "output_store": str(output_store),
        "status": "selected empirical baseline normalization",
        "pre_edge_window": record["pre_window"],
        "post_edge_window": record["post_window"],
        "pre_edge_range_ev": [record["pre_min_ev"], record["pre_max_ev"]],
        "post_edge_range_ev": [record["post_min_ev"], record["post_max_ev"]],
        "peak_region_protected_ev": [283.0, 290.0],
        "reference_energy_ev": record["reference_energy_ev"],
        "i0_normalization": "none",
        "ring_current_used_as_i0": False,
        "smoothing": "none",
        "quality_pixel_fraction": record["quality_pixel_fraction"],
        "positive_edge_jump_fraction": record["positive_edge_jump_fraction"],
        "median_edge_jump": record["median_edge_jump"],
        "median_pre_fit_rms": record["median_pre_fit_rms"],
        "median_post_fit_rms": record["median_post_fit_rms"],
        "dimensions": {name: int(size) for name, size in output.sizes.items()},
    }
    manifest_path = output_store.parent / "sdd3_primary_peak_normalized_manifest.json"
    manifest_path.write_text(
        json.dumps(manifest, indent=2) + "\n",
        encoding="utf-8",
    )
    output.close()
    return manifest
