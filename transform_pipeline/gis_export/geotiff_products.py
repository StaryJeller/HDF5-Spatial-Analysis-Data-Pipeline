"""Export canonical overview and fine-stack products as local-coordinate GeoTIFFs."""

from __future__ import annotations

import math
import re
from pathlib import Path

import numpy as np
import xarray as xr

from .coordinates import AffineTransform
from .raster_io import (
    GeoTIFFMetadata,
    create_sample_local_crs_wkt,
    write_geotiff_with_local_crs,
)

NODATA = np.float32(-9999.0)


def _regular_axis_spacing(values: np.ndarray, name: str) -> float:
    axis = np.asarray(values, dtype=np.float64)
    if axis.ndim != 1 or axis.size < 2 or not np.all(np.isfinite(axis)):
        raise ValueError(
            f"{name} must be a finite 1D coordinate with at least 2 cells."
        )
    differences = np.diff(axis)
    if not (np.all(differences > 0) or np.all(differences < 0)):
        raise ValueError(f"{name} coordinates must be strictly monotonic.")
    step = float(np.median(differences))
    tolerance = max(abs(step) * 1e-6, 1e-12)
    if not np.allclose(differences, step, rtol=1e-6, atol=tolerance):
        raise ValueError(
            f"{name} coordinates are irregular; a single affine is invalid."
        )
    return step


def _north_up_raster(
    data: np.ndarray,
    validity: np.ndarray,
    x: np.ndarray,
    y: np.ndarray,
) -> tuple[np.ndarray, np.ndarray, AffineTransform]:
    x = np.asarray(x, dtype=np.float64)
    y = np.asarray(y, dtype=np.float64)
    x_step = _regular_axis_spacing(x, "x")
    y_step = _regular_axis_spacing(y, "y")
    values = np.asarray(data, dtype=np.float32)
    valid = np.asarray(validity, dtype=bool)

    if values.shape[-2:] != (y.size, x.size) or valid.shape != values.shape:
        raise ValueError(
            "Data and validity mask dimensions do not match x/y coordinates."
        )

    if x_step < 0:
        values = values[..., ::-1]
        valid = valid[..., ::-1]
    if y_step > 0:
        values = values[..., ::-1, :]
        valid = valid[..., ::-1, :]

    west = float(min(x[0], x[-1]) - abs(x_step) / 2)
    north = float(max(y[0], y[-1]) + abs(y_step) / 2)
    transform = AffineTransform(
        a11=abs(x_step),
        a12=0.0,
        a21=0.0,
        a22=-abs(y_step),
        tx=west,
        ty=north,
    )
    valid &= np.isfinite(values)
    values = np.where(valid, values, NODATA).astype(np.float32, copy=False)
    return values, valid, transform


def export_overview_geotiff(
    source_store: Path,
    output_path: Path | None = None,
    sample_id: str | None = None,
    overwrite: bool = False,
    incident_energy_ev: float | None = None,
) -> Path:
    """Export the stitched overview's registered total-count map and validity mask."""
    source_store = Path(source_store).resolve()
    output_path = Path(
        output_path or source_store.parent / "mosaic_intensity_georeferenced.tif"
    ).resolve()
    sample_id = sample_id or source_store.parent.parent.name
    if incident_energy_ev is not None and (
        not math.isfinite(incident_energy_ev) or incident_energy_ev <= 0
    ):
        raise ValueError("incident_energy_ev must be a finite positive value.")

    source = xr.open_zarr(str(source_store), consolidated=True, chunks=None)
    try:
        required = {
            "mosaic_total_counts_registered",
            "mosaic_validity_mask",
            "x",
            "y",
        }
        missing = required.difference(source.variables)
        if missing:
            raise ValueError(
                f"Overview store is missing required variables: {sorted(missing)}"
            )
        data = np.asarray(source.mosaic_total_counts_registered.values)
        validity = np.asarray(source.mosaic_validity_mask.values, dtype=bool)
        x = np.asarray(source.x.values)
        y = np.asarray(source.y.values)
    finally:
        source.close()

    data, validity, transform = _north_up_raster(data, validity, x, y)
    metadata = GeoTIFFMetadata(
        affine_transform=transform,
        crs_wkt=create_sample_local_crs_wkt(sample_id),
        units="mm",
        description=f"Stitched overview registered counts for {sample_id}",
    )
    dataset_tags = {
        "sample_id": sample_id,
        "product_type": "stitched_overview_total_counts",
        "source_variable": "mosaic_total_counts_registered",
        "coordinate_reference": "sample-local; not geodetic",
        "crs_status": "synthetic projected compatibility CRS; not geodetic",
        "coordinate_units_status": "millimetres assumed; not read from source",
        "value_units": "counts",
    }
    band_descriptions = None
    band_tags = None
    if incident_energy_ev is not None:
        energy_text = f"{incident_energy_ev:.8g}"
        dataset_tags.update(
            {
                "incident_energy_eV": energy_text,
                "incident_energy_source": "operator-provided",
                "incident_energy_units": "eV",
            }
        )
        band_descriptions = (f"Incident energy {incident_energy_ev:.2f} eV",)
        band_tags = (
            {
                "incident_energy_eV": energy_text,
                "incident_energy_source": "operator-provided",
                "value_units": "counts",
            },
        )
    write_geotiff_with_local_crs(
        output_path,
        data,
        metadata,
        overwrite=overwrite,
        nodata=float(NODATA),
        dataset_tags=dataset_tags,
        band_descriptions=band_descriptions,
        band_tags=band_tags,
    )
    return output_path


def export_overview_spectrum_geotiff(
    source_store: Path,
    output_path: Path | None = None,
    sample_id: str | None = None,
    overwrite: bool = False,
    acquisition_incident_energy_ev: float | None = None,
) -> Path:
    """Export the stitched overview's per-pixel detector-channel counts."""
    source_store = Path(source_store).resolve()
    output_path = Path(
        output_path
        or source_store.parent / "mosaic_spectral_channels_georeferenced.tif"
    ).resolve()
    sample_id = sample_id or source_store.parent.parent.name
    if acquisition_incident_energy_ev is not None and (
        not math.isfinite(acquisition_incident_energy_ev)
        or acquisition_incident_energy_ev <= 0
    ):
        raise ValueError(
            "acquisition_incident_energy_ev must be a finite positive value."
        )

    source = xr.open_zarr(str(source_store), consolidated=True, chunks=None)
    try:
        required = {
            "mosaic_counts_registered",
            "mosaic_validity_mask",
            "channel",
            "x",
            "y",
        }
        missing = required.difference(source.variables)
        if missing:
            raise ValueError(
                "Spectral overview store is missing required variables: "
                f"{sorted(missing)}"
            )
        data = np.asarray(source.mosaic_counts_registered.values)
        validity = np.asarray(source.mosaic_validity_mask.values, dtype=bool)
        channels = np.asarray(source.channel.values, dtype=np.float64)
        x = np.asarray(source.x.values)
        y = np.asarray(source.y.values)
    finally:
        source.close()

    if data.ndim != 3 or data.shape[2] != channels.size:
        raise ValueError(
            "Spectral overview must have shape (y, x, channel) "
            "matching its channel axis."
        )
    if (
        channels.ndim != 1
        or channels.size == 0
        or not np.all(np.isfinite(channels))
        or np.any(np.diff(channels) <= 0)
    ):
        raise ValueError("Detector channels must be finite and strictly increasing.")

    band_data = np.moveaxis(data, -1, 0)
    band_validity = np.broadcast_to(validity, band_data.shape).copy()
    band_data, band_validity, transform = _north_up_raster(
        band_data, band_validity, x, y
    )
    channel_labels = tuple(f"SDD detector channel {value:g}" for value in channels)
    band_tags = tuple(
        {
            "detector_channel": f"{value:g}",
            "value_units": "counts",
        }
        for value in channels
    )
    dataset_tags = {
        "sample_id": sample_id,
        "product_type": "stitched_overview_spectral_channels",
        "source_variable": "mosaic_counts_registered",
        "band_axis": "detector_channel",
        "band_axis_units": "channel",
        "channel_energy_calibration": "none",
        "coordinate_reference": "sample-local; not geodetic",
        "crs_status": "synthetic projected compatibility CRS; not geodetic",
        "coordinate_units_status": "millimetres assumed; not read from source",
        "value_units": "counts",
    }
    if acquisition_incident_energy_ev is not None:
        dataset_tags.update(
            {
                "acquisition_incident_energy_eV": (
                    f"{acquisition_incident_energy_ev:.8g}"
                ),
                "acquisition_incident_energy_source": "operator-provided",
            }
        )
    metadata = GeoTIFFMetadata(
        affine_transform=transform,
        crs_wkt=create_sample_local_crs_wkt(sample_id),
        units="mm",
        description=(
            f"Stitched per-pixel SDD channel counts for {sample_id}; "
            "channel-to-energy calibration unavailable"
        ),
    )
    write_geotiff_with_local_crs(
        output_path,
        band_data,
        metadata,
        overwrite=overwrite,
        band_descriptions=channel_labels,
        band_tags=band_tags,
        dataset_tags=dataset_tags,
        nodata=float(NODATA),
    )
    return output_path


def export_fine_stack_geotiff(
    source_store: Path,
    output_path: Path | None = None,
    sample_id: str | None = None,
    overwrite: bool = False,
) -> Path:
    """Export SDD3 full-channel counts as one band per energy from a canonical stack."""
    source_store = Path(source_store).resolve()
    output_path = Path(
        output_path
        or source_store.parent / "sdd3_integrated_counts_by_energy_georeferenced.tif"
    ).resolve()
    sample_id = sample_id or source_store.parent.parent.name

    source = xr.open_zarr(str(source_store), consolidated=True, chunks=None)
    try:
        required = {
            "detector_total_counts_registered",
            "detector_validity_mask",
            "incident_energy",
            "detector",
            "detector_channel",
            "x",
            "y",
        }
        missing = required.difference(source.variables)
        if missing:
            raise ValueError(
                f"Fine-stack store is missing required variables: {sorted(missing)}"
            )
        detector_ids = [str(value) for value in source.detector.values]
        sdd3_indexes = [
            index
            for index, detector_id in enumerate(detector_ids)
            if re.fullmatch(r"sdd3(?:_\d+)?", detector_id, flags=re.IGNORECASE)
        ]
        if len(sdd3_indexes) != 1:
            raise ValueError(
                "Expected exactly one SDD3 detector in the fine-stack store; "
                f"found {len(sdd3_indexes)} in {detector_ids}."
            )
        detector_index = sdd3_indexes[0]
        channel_count = int(source.sizes["detector_channel"])
        data = np.asarray(
            source.detector_total_counts_registered.isel(detector=detector_index).values
        )
        validity = np.asarray(
            source.detector_validity_mask.isel(detector=detector_index).values,
            dtype=bool,
        )
        energy = np.asarray(source.incident_energy.values, dtype=np.float64)
        energy_source = source.incident_energy.attrs.get("source")
        x = np.asarray(source.x.values)
        y = np.asarray(source.y.values)
    finally:
        source.close()

    if data.shape[0] != energy.size:
        raise ValueError(
            "Fine-stack band count does not match the incident-energy axis."
        )
    data, validity, transform = _north_up_raster(data, validity, x, y)
    descriptions = tuple(f"Incident energy {value:.2f} eV" for value in energy)
    band_tags = tuple(
        {
            "incident_energy_eV": f"{value:.8g}",
            "value_units": "counts",
        }
        for value in energy
    )
    metadata = GeoTIFFMetadata(
        affine_transform=transform,
        crs_wkt=create_sample_local_crs_wkt(sample_id),
        units="mm",
        description=f"SDD3 full-channel counts by incident energy for {sample_id}",
    )
    dataset_tags = {
        "sample_id": sample_id,
        "product_type": "fine_stack_sdd3_integrated_counts",
        "source_variable": "detector_total_counts_registered",
        "source_detector": detector_ids[detector_index],
        "band_axis": "incident_energy",
        "incident_energy_units": "eV",
        "channel_integration": f"sum over {channel_count} detector channels",
        "background_subtraction": "none",
        "i0_normalization": "none",
        "coordinate_reference": "sample-local; not geodetic",
        "crs_status": "synthetic projected compatibility CRS; not geodetic",
        "coordinate_units_status": "millimetres assumed; not read from source",
        "value_units": "counts",
    }
    if energy_source is not None:
        dataset_tags["incident_energy_source"] = str(energy_source)
    write_geotiff_with_local_crs(
        output_path,
        data,
        metadata,
        overwrite=overwrite,
        band_descriptions=descriptions,
        band_tags=band_tags,
        nodata=float(NODATA),
        dataset_tags=dataset_tags,
    )
    return output_path
