"""GeoTIFF export with proper spatial metadata for QGIS compatibility.

This module delegates to the gis_export submodule for local-coordinate GeoTIFF output.
See transform_pipeline.gis_export.raster_io for complete documentation.
"""

from pathlib import Path

import numpy as np
import xarray as xr

from transform_pipeline.gis_export.raster_io import (
    write_geotiff_with_local_crs,
    write_local_affine_tiff,
    write_overview_product,
    write_roi_product,
)
from transform_pipeline.gis_export.coordinates import AffineTransform


def write_geotiff(
    path: Path,
    data: np.ndarray | xr.DataArray,
    affine_transform: AffineTransform | None = None,
    description: str = "",
    sample_id: str = "",
    roi_id: str = "",
    product_type: str = "intensity",
    overwrite: bool = False,
) -> None:
    """Write a spatially referenced GeoTIFF/TIFF for QGIS.

    For quadrant overviews, use write_overview_product().
    For targeted ROI fine-stack products, use write_roi_product().

    Args:
        path: Output file path (.tif or .tiff).
        data: 2D image array or DataArray.
        affine_transform: AffineTransform mapping pixels to (x_mm, y_mm).
                          If None, identity transform is used.
        description: Descriptive metadata.
        sample_id: Sample identifier (for file naming and metadata).
        roi_id: ROI identifier (if product is from a targeted fine-stack).
        product_type: "intensity", "feature_class", "spectral_class", etc.
        overwrite: If False, raise error if file exists.

    Raises:
        ValueError: If affine_transform is None (required).
        FileExistsError: If file exists and overwrite=False.
    """
    if affine_transform is None:
        raise ValueError(
            "affine_transform is required for spatially correct GeoTIFF export. "
            "Use AffineTransform(...) or write_overview_product()/write_roi_product() helpers."
        )

    write_local_affine_tiff(
        path,
        data,
        affine_transform,
        description=description,
        units="mm",
        overwrite=overwrite,
    )

