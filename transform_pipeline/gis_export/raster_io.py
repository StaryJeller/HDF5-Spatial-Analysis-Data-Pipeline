"""GeoTIFF and TIFF export with proper spatial metadata for QGIS compatibility."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import NamedTuple

import numpy as np
import rasterio
import xarray as xr
from rasterio.crs import CRS
from rasterio.transform import Affine

from .coordinates import AffineTransform


class GeoTIFFMetadata(NamedTuple):
    """Spatial metadata for GeoTIFF or locally-projected TIFF."""

    affine_transform: AffineTransform
    crs_wkt: str | None = None
    units: str = "mm"
    description: str = ""


def write_geotiff_with_local_crs(
    path: Path,
    data: np.ndarray | xr.DataArray,
    metadata: GeoTIFFMetadata,
    overwrite: bool = False,
    *,
    dataset_tags: Mapping[str, str] | None = None,
    band_descriptions: Sequence[str] | None = None,
    band_tags: Sequence[Mapping[str, str]] | None = None,
    nodata: float | None = None,
) -> None:
    """Write a standards-compliant GeoTIFF with an optional local CRS.

    Args:
        path: Output file path.
        data: 2D image or band-first 3D array.
        metadata: Spatial metadata including affine transform and CRS.
        overwrite: If False, raise error if file exists.
        dataset_tags: Additional GeoTIFF dataset tags.
        band_descriptions: Optional description for each raster band.
        band_tags: Optional tags for each raster band.
        nodata: Optional floating-point nodata value.

    Notes:
        - AffineTransform maps (column, row) pixel coordinates to (x, y).
        - The transform origin is the upper-left pixel corner.
        - No geographic projection is assumed for local sample coordinates.
    """
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)

    if path.exists() and not overwrite:
        raise FileExistsError(f"{path} already exists; use overwrite=True to replace")

    if isinstance(data, xr.DataArray):
        data = data.values

    data = np.asarray(data, dtype=np.float32)
    if data.ndim == 2:
        bands = data[np.newaxis, ...]
    elif data.ndim == 3:
        bands = data
    else:
        raise ValueError(f"Expected 2D or band-first 3D array, got shape {data.shape}")

    geotransform = metadata.affine_transform.to_gdal_geotransform()
    transform = Affine.from_gdal(*geotransform)
    crs = CRS.from_wkt(metadata.crs_wkt) if metadata.crs_wkt else None
    if band_descriptions is not None and len(band_descriptions) != bands.shape[0]:
        raise ValueError("band_descriptions must have one entry per raster band.")
    if band_tags is not None and len(band_tags) != bands.shape[0]:
        raise ValueError("band_tags must have one mapping per raster band.")

    profile = {
        "driver": "GTiff",
        "height": bands.shape[1],
        "width": bands.shape[2],
        "count": bands.shape[0],
        "dtype": "float32",
        "transform": transform,
        "crs": crs,
        "compress": "deflate",
        "predictor": 3,
        "BIGTIFF": "IF_SAFER",
        "tiled": True,
        "blockxsize": 128,
        "blockysize": 128,
        "interleave": "band",
    }
    if nodata is not None:
        profile["nodata"] = nodata

    with rasterio.open(path, "w", **profile) as dataset:
        dataset.write(bands)
        dataset.update_tags(
            description=metadata.description,
            coordinate_units=metadata.units,
            AREA_OR_POINT="Area",
            **(dataset_tags or {}),
        )
        if band_descriptions is not None:
            for index, description in enumerate(band_descriptions, start=1):
                dataset.set_band_description(index, description)
        if band_tags is not None:
            for index, tags in enumerate(band_tags, start=1):
                dataset.update_tags(
                    index,
                    **{key: str(value) for key, value in tags.items()},
                )


def write_local_affine_tiff(
    path: Path,
    data: np.ndarray | xr.DataArray,
    affine_transform: AffineTransform,
    description: str = "",
    units: str = "mm",
    overwrite: bool = False,
) -> None:
    """Write TIFF with local affine spatial metadata (no geographic CRS).

    This is the recommended output format for laboratory/sample-local coordinates
    that should not be projected to Earth coordinates.

    Args:
        path: Output file path.
        data: 2D image array.
        affine_transform: Maps pixel (column, row) to sample coordinates.
        description: Descriptive metadata.
        units: Units string (default "mm").
        overwrite: If False, raise error if file exists.
    """
    metadata = GeoTIFFMetadata(
        affine_transform=affine_transform,
        crs_wkt=None,
        units=units,
        description=description,
    )
    write_geotiff_with_local_crs(path, data, metadata, overwrite=overwrite)


def create_local_crs_wkt(
    units: str = "mm", center_x: float = 0.0, center_y: float = 0.0
) -> str:
    """Generate WKT for a local engineering CRS centered on sample.

    Args:
        units: Length units ("mm", "micron", etc.).
        center_x: X coordinate identifying the CRS origin policy.
        center_y: Y coordinate identifying the CRS origin policy.

    Returns:
        WKT string defining a local engineering coordinate system.
    """
    unit_map = {
        "mm": ("millimetre", 0.001),
        "micron": ("micron", 1e-6),
        "um": ("micron", 1e-6),
        "nm": ("nanometre", 1e-9),
    }

    if units not in unit_map:
        raise ValueError(f"Unsupported units: {units}")

    unit_name, unit_to_meters = unit_map[units]

    origin_name = f"origin_{center_x:g}_{center_y:g}".replace("-", "minus_")
    wkt = (
        f'LOCAL_CS["Local_Sample_Coordinates_{units}_{origin_name}",'
        f'LOCAL_DATUM["Sample_local_datum",32767],'
        f'UNIT["{unit_name}",{unit_to_meters}],'
        'AXIS["X",EAST],AXIS["Y",NORTH]]'
    )

    return wkt


def create_sample_local_crs_wkt(sample_id: str, units: str = "mm") -> str:
    """Create a synthetic projected CRS for QGIS, not a geodetic reference."""
    unit_map = {
        "mm": ("millimetre", 0.001),
        "micron": ("micron", 1e-6),
        "um": ("micron", 1e-6),
        "nm": ("nanometre", 1e-9),
    }
    if units not in unit_map:
        raise ValueError(f"Unsupported units: {units}")
    unit_name, unit_to_meters = unit_map[units]
    safe_id = sample_id.replace('"', '""')
    return (
        f'PROJCS["{safe_id}_sample_local_{units}",'
        f'GEOGCS["{safe_id}_local_base",'
        f'DATUM["{safe_id}_local_datum",SPHEROID["local_sphere",6371000,0]],'
        'PRIMEM["Greenwich",0],UNIT["degree",0.0174532925199433]],'
        'PROJECTION["Transverse_Mercator"],'
        'PARAMETER["latitude_of_origin",0],'
        'PARAMETER["central_meridian",0],'
        'PARAMETER["scale_factor",1],'
        'PARAMETER["false_easting",0],'
        'PARAMETER["false_northing",0],'
        f'UNIT["{unit_name}",{unit_to_meters}]]'
    )


def write_overview_product(
    path: Path,
    overview_data: np.ndarray | xr.DataArray,
    affine_transform: AffineTransform,
    sample_id: str,
    product_type: str = "intensity",
    overwrite: bool = False,
) -> None:
    """Write an overview product (intensity, feature class, etc.) as local-CRS TIFF.

    Args:
        path: Output file path.
        overview_data: 2D image array.
        affine_transform: Maps pixel to sample-local (x_mm, y_mm).
        sample_id: Sample identifier for metadata.
        product_type: "intensity", "feature_class", "validity_mask".
        overwrite: If False, raise error if file exists.
    """
    descriptions = {
        "intensity": f"Quadrant overview intensity, sample {sample_id}",
        "feature_class": f"Spatial feature class map, sample {sample_id}",
        "validity_mask": f"Pixel validity mask, sample {sample_id}",
        "edge_distance": f"Distance to sample edge (mm), sample {sample_id}",
    }

    description = descriptions.get(product_type, f"Overview {product_type}")

    write_local_affine_tiff(
        path,
        overview_data,
        affine_transform,
        description=description,
        units="mm",
        overwrite=overwrite,
    )


def write_roi_product(
    path: Path,
    roi_data: np.ndarray | xr.DataArray,
    affine_transform: AffineTransform,
    sample_id: str,
    roi_id: str,
    product_type: str = "spectral_class",
    overwrite: bool = False,
) -> None:
    """Write a targeted ROI fine-stack derived product as local-CRS TIFF.

    Args:
        path: Output file path.
        roi_data: 2D image array (single energy slice or derived product).
        affine_transform: Maps pixel to sample-local (x_mm, y_mm).
        sample_id: Parent sample identifier.
        roi_id: ROI identifier.
        product_type: "spectral_class", "edge_jump", "xanes_norm", etc.
        overwrite: If False, raise error if file exists.
    """
    descriptions = {
        "spectral_class": f"XANES spectral class map, {roi_id} in {sample_id}",
        "edge_jump": f"K-edge jump amplitude, {roi_id} in {sample_id}",
        "xanes_norm": f"Normalized XANES map, {roi_id} in {sample_id}",
        "carbon_intensity": f"Carbon K-edge intensity, {roi_id} in {sample_id}",
    }

    description = descriptions.get(product_type, f"ROI {product_type}")

    write_local_affine_tiff(
        path,
        roi_data,
        affine_transform,
        description=description,
        units="mm",
        overwrite=overwrite,
    )
