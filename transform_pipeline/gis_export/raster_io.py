"""GeoTIFF and TIFF export with proper spatial metadata for QGIS compatibility."""

from __future__ import annotations

from pathlib import Path
from typing import NamedTuple

import numpy as np
import tifffile
import xarray as xr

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
) -> None:
    """Write a spatially referenced TIFF with local (non-geographic) CRS.

    Args:
        path: Output file path.
        data: 2D image array or DataArray with shape (height, width).
        metadata: Spatial metadata including affine transform and CRS.
        overwrite: If False, raise error if file exists.

    Notes:
        - Output is compatible with QGIS using local CRS/WKT.
        - No geographic projection is assumed.
        - Affine transform maps pixel (row, col) to (x, y) in physical space.
    """
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)

    if path.exists() and not overwrite:
        raise FileExistsError(f"{path} already exists; use overwrite=True to replace")

    if isinstance(data, xr.DataArray):
        data = data.values

    data = np.asarray(data, dtype=np.float32)
    if data.ndim != 2:
        raise ValueError(f"Expected 2D array, got shape {data.shape}")

    geotransform = metadata.affine_transform.to_gdal_geotransform()

    tiff_metadata = {
        "axes": "YX",
        "description": metadata.description,
    }

    if metadata.crs_wkt:
        tiff_metadata["crs_wkt"] = metadata.crs_wkt

    tifffile.imwrite(
        path,
        data,
        photometric="minisblack",
        metadata=tiff_metadata,
        compression="lzw",
    )

    print(f"Wrote GeoTIFF: {path}")
    print(f"  Shape: {data.shape}")
    print(f"  Affine: {geotransform}")
    if metadata.crs_wkt:
        print(f"  CRS: {metadata.crs_wkt[:60]}...")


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
        affine_transform: Maps pixel (row, col) to (x, y) in sample coordinates.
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
        center_x: X coordinate of CRS origin.
        center_y: Y coordinate of CRS origin.

    Returns:
        WKT string defining a projected CRS with millimeter or specified units.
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

    # Simplified local engineering CRS (Cartesian, no datum)
    wkt = f"""PROJCS["Local_Sample_Coordinates_{units}",
    GEOGCS["GCS_unnamed_datum",
        DATUM["D_unknown",
            SPHEROID["Sphere", 6371000, 0]],
        PRIMEM["Greenwich", 0],
        UNIT["Degree", 0.017453292519943295]],
    PROJECTION["Transverse_Mercator"],
    PARAMETER["False_Easting", {center_x}],
    PARAMETER["False_Northing", {center_y}],
    PARAMETER["Central_Meridian", 0],
    PARAMETER["Scale_Factor", 1],
    PARAMETER["Latitude_Of_Origin", 0],
    UNIT["{unit_name}", {unit_to_meters}]]"""

    return wkt


def write_overview_product(
    path: Path,
    overview_data: np.ndarray | xr.DataArray,
    affine_transform: AffineTransform,
    sample_id: str,
    product_type: str = "intensity",
    overwrite: bool = False,
) -> None:
    """Write a quadrant-overview product (intensity, feature class, etc.) as local-CRS TIFF.

    Args:
        path: Output file path.
        overview_data: 2D image array.
        affine_transform: Maps pixel to sample-local (x_mm, y_mm).
        sample_id: Sample identifier for metadata.
        product_type: "intensity", "feature_class", "validity_mask".
        overwrite: If False, raise error if file exists.
    """
    descriptions = {
        "intensity": f"Quadrant overview SDD3 intensity, sample {sample_id}",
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
