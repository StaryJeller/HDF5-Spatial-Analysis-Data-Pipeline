from __future__ import annotations

import json
from pathlib import Path
import shutil

import numpy as np
import xarray as xr

from transform_pipeline.io.readers.cls_sgm import reconstruct_detectors
from transform_pipeline.io.writers.tiff import write_shift_csv
from transform_pipeline.transforms.detectors import register_detectors
from .discovery import EnergyAcquisition, discover_stack_hdf5


def choose_registration_edge_margin(columns: int) -> int:
    """Choose a conservative shift-scoring margin for the raster width.

    The established 16-pixel margin remains appropriate for normal 302-column
    rasters. A 24-column XANES raster instead uses four columns on each edge,
    leaving 16 interior columns for correlation scoring.
    """
    if columns < 7:
        raise ValueError(
            f"Raster width {columns} is too small for row-shift measurement."
        )
    return min(16, max(2, columns // 6))


def _energy_dataset(acquisition, reconstruction, registration) -> xr.Dataset:
    energy = np.asarray([acquisition.incident_energy_ev], dtype=np.float64)
    detector_ids = np.asarray(registration.detector_ids, dtype=str)
    y = np.asarray(reconstruction.geometry.y_axis, dtype=np.float64)
    x = np.asarray(reconstruction.geometry.x_axis, dtype=np.float64)
    channel = np.arange(registration.cubes.shape[-1], dtype=np.int32)
    if registration.combined_cube is None:
        raise ValueError("XANES stack requires a detector combination mode other than 'none'.")

    return xr.Dataset(
        data_vars={
            "detector_counts_registered": (
                ("incident_energy", "detector", "y", "x", "detector_channel"),
                registration.cubes[np.newaxis, ...].astype(np.float32, copy=False),
            ),
            "combined_counts_registered": (
                ("incident_energy", "y", "x", "detector_channel"),
                registration.combined_cube[np.newaxis, ...].astype(np.float32, copy=False),
            ),
            "detector_total_counts_registered": (
                ("incident_energy", "detector", "y", "x"),
                registration.total_counts[np.newaxis, ...].astype(np.float32, copy=False),
            ),
            "combined_total_counts_registered": (
                ("incident_energy", "y", "x"),
                registration.combined_total_counts[np.newaxis, ...].astype(np.float32, copy=False),
            ),
            "detector_validity_mask": (
                ("incident_energy", "detector", "y", "x"),
                registration.validity_masks[np.newaxis, ...],
            ),
            "combined_validity_mask": (
                ("incident_energy", "y", "x"),
                registration.combined_validity_mask[np.newaxis, ...],
            ),
            "acquisition_index": (("incident_energy",), np.asarray([acquisition.acquisition_index], dtype=np.int32)),
            "energy_directory": (("incident_energy",), np.asarray([acquisition.directory.name], dtype="U128")),
            "flyer_csv": (("incident_energy",), np.asarray([acquisition.csv_file.name], dtype="U64")),
        },
        coords={
            "incident_energy": ("incident_energy", energy, {"units": "eV", "long_name": "incident photon energy"}),
            "detector": detector_ids,
            "y": ("y", y, {"long_name": "local scan Y coordinate"}),
            "x": ("x", x, {"long_name": "local scan X coordinate"}),
            "detector_channel": (
                "detector_channel", channel,
                {"long_name": "SDD pulse-height channel index", "calibration_status": "uncalibrated"},
            ),
        },
        attrs={
            "title": "Registered CLS SGM carbon K-edge energy stack",
            "schema_version": "0.1.0",
            "spectral_axis": "incident_energy",
            "detector_spectral_axis": "detector_channel",
            "registration_policy": "independent profile per incident energy and detector",
            "combination_mode": registration.combination_mode,
            "coordinate_reference": "local CLS scan coordinates; no CRS assigned",
        },
    )


def _encoding(dataset: xr.Dataset) -> dict:
    result = {}
    for name, variable in dataset.data_vars.items():
        if variable.dims == ("incident_energy", "detector", "y", "x", "detector_channel"):
            result[name] = {"chunks": (1, 1, min(32, variable.sizes["y"]), min(32, variable.sizes["x"]), min(64, variable.sizes["detector_channel"]))}
        elif variable.dims == ("incident_energy", "y", "x", "detector_channel"):
            result[name] = {"chunks": (1, min(32, variable.sizes["y"]), min(32, variable.sizes["x"]), min(64, variable.sizes["detector_channel"]))}
        elif "y" in variable.dims and "x" in variable.dims:
            result[name] = {"chunks": tuple(1 if dim in {"incident_energy", "detector"} else min(64, variable.sizes[dim]) for dim in variable.dims)}
    return result


def process_energy_stack(
    stack_root: Path,
    acquisitions: tuple[EnergyAcquisition, ...],
    output_store: Path,
    combination_mode: str = "sum",
    overwrite: bool = False,
    resume: bool = False,
) -> dict:
    stack_root = Path(stack_root).resolve()
    output_store = Path(output_store).resolve()
    if overwrite and output_store.exists():
        shutil.rmtree(output_store)
    if output_store.exists() and not resume:
        raise FileExistsError(f"Output exists: {output_store}. Use --resume or --overwrite.")

    h5_path = discover_stack_hdf5(stack_root)
    output_store.parent.mkdir(parents=True, exist_ok=True)
    shift_root = output_store.parent / "energy_detector_shifts"
    shift_root.mkdir(parents=True, exist_ok=True)

    completed: set[float] = set()
    if output_store.exists() and resume:
        existing = xr.open_zarr(str(output_store), consolidated=True, chunks=None)
        try:
            completed = {float(value) for value in existing.incident_energy.values}
        finally:
            existing.close()

    processed = []
    for position, acquisition in enumerate(acquisitions, start=1):
        energy = acquisition.incident_energy_ev
        if energy in completed:
            continue
        print(f"[{position}/{len(acquisitions)}] Processing {energy:.2f} eV: {acquisition.directory.name}")
        reconstruction = reconstruct_detectors(h5_path, acquisition.detector_files)
        registration_edge_margin = choose_registration_edge_margin(
            reconstruction.geometry.columns
        )
        registration = register_detectors(
            reconstruction,
            combination_mode=combination_mode,
            registration_edge_margin=registration_edge_margin,
        )
        dataset = _energy_dataset(acquisition, reconstruction, registration)
        if output_store.exists():
            dataset.to_zarr(str(output_store), mode="a", append_dim="incident_energy", consolidated=True)
        else:
            dataset.to_zarr(
                str(output_store), mode="w", consolidated=True,
                zarr_format=2, encoding=_encoding(dataset),
            )
        energy_shift_dir = shift_root / f"{energy:07.2f}eV"
        energy_shift_dir.mkdir(parents=True, exist_ok=True)
        for detector_id, shifts in registration.shifts_by_detector.items():
            write_shift_csv(energy_shift_dir / f"{detector_id}_subpixel_shifts.csv", shifts)
        processed.append(energy)
        dataset.close()

    final = xr.open_zarr(str(output_store), consolidated=True, chunks=None)
    try:
        dimensions = {name: int(size) for name, size in final.sizes.items()}
        energies = [float(value) for value in final.incident_energy.values]
        if energies != sorted(energies):
            raise ValueError("Output incident energies are not ascending.")
    finally:
        final.close()

    manifest = {
        "stack_root": str(stack_root),
        "stack_hdf5": str(h5_path),
        "output_store": str(output_store),
        "combination_mode": combination_mode,
        "registration_edge_margin_policy": "min(16, max(2, columns // 6))",
        "string_dtype_policy": {
            "energy_directory": "U128",
            "flyer_csv": "U64"
        },
        "requested_energy_count": len(acquisitions),
        "processed_this_run": processed,
        "completed_energies": energies,
        "dimensions": dimensions,
        "schema": {
            "incident_energy": "incident photon energy in eV",
            "detector_channel": "uncalibrated SDD pulse-height channel",
        },
    }
    manifest_path = output_store.parent / "xanes_stack_manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return manifest
