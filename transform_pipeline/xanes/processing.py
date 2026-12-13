from __future__ import annotations

import hashlib
import json
import shutil
from pathlib import Path

import numpy as np
import xarray as xr

from transform_pipeline.io.readers.cls_sgm import reconstruct_detectors
from transform_pipeline.io.writers.tiff import write_shift_csv
from transform_pipeline.transforms.detectors import register_detectors

from .discovery import EnergyAcquisition, discover_stack_hdf5


def choose_registration_edge_margin(columns: int) -> int:
    """Choose a conservative shift-scoring margin for the raster width.

    The established 16-pixel margin remains appropriate for normal 302-column
    rasters. Narrower XANES rasters use a proportionally smaller margin.
    """
    if columns < 7:
        raise ValueError(
            f"Raster width {columns} is too small for row-shift measurement."
        )
    return min(16, max(2, columns // 6))


def _energy_dataset(
    acquisition, reconstruction, registration, fingerprint: str
) -> xr.Dataset:
    energy = np.asarray([acquisition.incident_energy_ev], dtype=np.float64)
    detector_ids = np.asarray(registration.detector_ids, dtype=str)
    y = np.asarray(reconstruction.geometry.y_axis, dtype=np.float64)
    x = np.asarray(reconstruction.geometry.x_axis, dtype=np.float64)
    channel = np.arange(registration.cubes.shape[-1], dtype=np.int32)
    if registration.combined_cube is None:
        raise ValueError(
            "XANES stack requires a detector combination mode other than 'none'."
        )

    return xr.Dataset(
        data_vars={
            "detector_counts_registered": (
                ("incident_energy", "detector", "y", "x", "detector_channel"),
                registration.cubes[np.newaxis, ...].astype(np.float32, copy=False),
            ),
            "combined_counts_registered": (
                ("incident_energy", "y", "x", "detector_channel"),
                registration.combined_cube[np.newaxis, ...].astype(
                    np.float32, copy=False
                ),
            ),
            "detector_total_counts_registered": (
                ("incident_energy", "detector", "y", "x"),
                registration.total_counts[np.newaxis, ...].astype(
                    np.float32, copy=False
                ),
            ),
            "combined_total_counts_registered": (
                ("incident_energy", "y", "x"),
                registration.combined_total_counts[np.newaxis, ...].astype(
                    np.float32, copy=False
                ),
            ),
            "detector_validity_mask": (
                ("incident_energy", "detector", "y", "x"),
                registration.validity_masks[np.newaxis, ...],
            ),
            "combined_validity_mask": (
                ("incident_energy", "y", "x"),
                registration.combined_validity_mask[np.newaxis, ...],
            ),
            "acquisition_index": (
                ("incident_energy",),
                np.asarray([acquisition.acquisition_index], dtype=np.int32),
            ),
            "energy_directory": (
                ("incident_energy",),
                np.asarray([acquisition.directory.name], dtype="U128"),
            ),
            "flyer_csv": (
                ("incident_energy",),
                np.asarray([acquisition.csv_file.name], dtype="U64"),
            ),
            "source_fingerprint": (
                ("incident_energy",),
                np.asarray([fingerprint], dtype="U64"),
            ),
        },
        coords={
            "incident_energy": (
                "incident_energy",
                energy,
                {
                    "units": "eV",
                    "long_name": "incident photon energy",
                    "source": "acquisition directory name",
                },
            ),
            "detector": detector_ids,
            "y": ("y", y, {"long_name": "local scan Y coordinate"}),
            "x": ("x", x, {"long_name": "local scan X coordinate"}),
            "detector_channel": (
                "detector_channel",
                channel,
                {
                    "long_name": "SDD pulse-height channel index",
                    "calibration_status": "uncalibrated",
                },
            ),
        },
        attrs={
            "title": "Registered CLS SGM incident-energy stack",
            "schema_version": "0.1.0",
            "spectral_axis": "incident_energy",
            "detector_spectral_axis": "detector_channel",
            "registration_policy": (
                "independent profile per incident energy and detector"
            ),
            "combination_mode": registration.combination_mode,
            "coordinate_reference": "local CLS scan coordinates; no CRS assigned",
        },
    )


def _encoding(dataset: xr.Dataset) -> dict:
    result = {}
    for name, variable in dataset.data_vars.items():
        if variable.dims == (
            "incident_energy",
            "detector",
            "y",
            "x",
            "detector_channel",
        ):
            result[name] = {
                "chunks": (
                    1,
                    1,
                    min(32, variable.sizes["y"]),
                    min(32, variable.sizes["x"]),
                    min(64, variable.sizes["detector_channel"]),
                )
            }
        elif variable.dims == ("incident_energy", "y", "x", "detector_channel"):
            result[name] = {
                "chunks": (
                    1,
                    min(32, variable.sizes["y"]),
                    min(32, variable.sizes["x"]),
                    min(64, variable.sizes["detector_channel"]),
                )
            }
        elif "y" in variable.dims and "x" in variable.dims:
            result[name] = {
                "chunks": tuple(
                    1
                    if dim in {"incident_energy", "detector"}
                    else min(64, variable.sizes[dim])
                    for dim in variable.dims
                )
            }
    return result


def _source_fingerprint(h5_path: Path, acquisition: EnergyAcquisition) -> str:
    files = (h5_path, acquisition.csv_file, *acquisition.detector_files)
    records = []
    for path in files:
        path = Path(path).resolve()
        stat = path.stat()
        records.append((str(path), stat.st_size, stat.st_mtime_ns))
    payload = json.dumps(records, separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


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
    if overwrite and resume:
        raise ValueError("Choose either overwrite or resume, not both.")
    if combination_mode not in {"sum", "mean"}:
        raise ValueError("XANES stack requires sum or mean detector combination.")
    if not acquisitions:
        raise ValueError("At least one energy acquisition is required.")
    detector_names = tuple(path.name for path in acquisitions[0].detector_files)
    if not detector_names or any(
        tuple(path.name for path in item.detector_files) != detector_names
        for item in acquisitions[1:]
    ):
        raise ValueError("Detector files must match across energy acquisitions.")
    if output_store == stack_root or output_store in stack_root.parents:
        raise ValueError("Output store must not contain the input stack.")
    for acquisition in acquisitions:
        directory = acquisition.directory.resolve()
        if (
            output_store == directory
            or output_store in directory.parents
            or directory in output_store.parents
        ):
            raise ValueError("Output store must not overlap an acquisition directory.")
    h5_path = discover_stack_hdf5(stack_root)
    fingerprints = {
        acquisition.incident_energy_ev: _source_fingerprint(h5_path, acquisition)
        for acquisition in acquisitions
    }
    if len(fingerprints) != len(acquisitions):
        raise ValueError("Duplicate incident energies are not supported.")
    requested_energies = [item.incident_energy_ev for item in acquisitions]
    if requested_energies != sorted(requested_energies):
        raise ValueError("Requested incident energies must be ascending.")
    shift_directories = {f"{energy:07.2f}eV" for energy in requested_energies}
    if len(shift_directories) != len(requested_energies):
        raise ValueError("Incident energies collide at shift-table precision.")
    shift_root = output_store.parent / "energy_detector_shifts"
    manifest_path = output_store.parent / "xanes_stack_manifest.json"
    if manifest_path.exists():
        existing_manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        manifest_store = existing_manifest.get("output_store")
        if (
            not isinstance(manifest_store, str)
            or Path(manifest_store).resolve() != output_store
        ):
            raise ValueError(
                "The output directory belongs to another XANES store; "
                "choose a separate directory."
            )
    elif shift_root.exists() and not output_store.exists():
        raise ValueError(
            "The output directory contains unclaimed shift tables; "
            "choose a separate directory."
        )
    if overwrite and output_store.exists():
        shutil.rmtree(output_store)
    if output_store.exists() and not resume:
        raise FileExistsError(
            f"Output exists: {output_store}. Use --resume or --overwrite."
        )

    output_store.parent.mkdir(parents=True, exist_ok=True)
    shift_root.mkdir(parents=True, exist_ok=True)

    completed: set[float] = set()
    if output_store.exists() and resume:
        existing = xr.open_zarr(str(output_store), consolidated=True, chunks=None)
        try:
            energies = [float(value) for value in existing.incident_energy.values]
            if energies != sorted(set(energies)):
                raise ValueError(
                    "Existing incident energies must be unique and ascending."
                )
            if "source_fingerprint" not in existing:
                raise ValueError(
                    "Existing store lacks source fingerprints; "
                    "rebuild it rather than resuming."
                )
            if existing.attrs.get("combination_mode") != combination_mode:
                raise ValueError(
                    "Existing store uses a different detector combination mode."
                )
            for energy, fingerprint in zip(
                energies, existing.source_fingerprint.values, strict=True
            ):
                if fingerprints.get(energy) != str(fingerprint):
                    raise ValueError(
                        f"Source inputs for {energy:g} eV do not match "
                        "the existing store."
                    )
                shift_dir = shift_root / f"{energy:07.2f}eV"
                for detector_name in detector_names:
                    shift_file = (
                        shift_dir / f"{Path(detector_name).stem}_subpixel_shifts.csv"
                    )
                    if not shift_file.is_file():
                        raise ValueError(f"Missing shift table: {shift_file}")
            completed = set(energies)
            remaining = [
                energy for energy in requested_energies if energy not in completed
            ]
            if energies and remaining and min(remaining) <= energies[-1]:
                raise ValueError("Cannot append an energy before an existing energy.")
        finally:
            existing.close()

    processed = []
    for position, acquisition in enumerate(acquisitions, start=1):
        energy = acquisition.incident_energy_ev
        if energy in completed:
            continue
        print(
            f"[{position}/{len(acquisitions)}] Processing {energy:.2f} eV: "
            f"{acquisition.directory.name}"
        )
        reconstruction = reconstruct_detectors(h5_path, acquisition.detector_files)
        registration_edge_margin = choose_registration_edge_margin(
            reconstruction.geometry.columns
        )
        registration = register_detectors(
            reconstruction,
            combination_mode=combination_mode,
            registration_edge_margin=registration_edge_margin,
        )
        dataset = _energy_dataset(
            acquisition, reconstruction, registration, fingerprints[energy]
        )
        energy_shift_dir = shift_root / f"{energy:07.2f}eV"
        energy_shift_dir.mkdir(parents=True, exist_ok=True)
        for detector_id, shifts in registration.shifts_by_detector.items():
            write_shift_csv(
                energy_shift_dir / f"{detector_id}_subpixel_shifts.csv", shifts
            )
        if output_store.exists():
            dataset.to_zarr(
                str(output_store),
                mode="a",
                append_dim="incident_energy",
                consolidated=True,
            )
        else:
            dataset.to_zarr(
                str(output_store),
                mode="w",
                consolidated=True,
                zarr_format=2,
                encoding=_encoding(dataset),
            )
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
        "string_dtype_policy": {"energy_directory": "U128", "flyer_csv": "U64"},
        "requested_energy_count": len(acquisitions),
        "processed_this_run": processed,
        "completed_energies": energies,
        "dimensions": dimensions,
        "schema": {
            "incident_energy": "incident photon energy in eV",
            "detector_channel": "uncalibrated SDD pulse-height channel",
        },
    }
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return manifest
