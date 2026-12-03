"""GIS export infrastructure for multiscale XANES sample analysis.

This module supports exporting spatially resolved XANES data with correct
coordinate linkage to QGIS-compatible formats (GeoTIFF, GeoPackage).

Key concepts:
- Sample-local coordinates: physical millimeter coordinates (x_mm, y_mm)
  in the reference frame of each sample's stitched quadrant overview.
- Normalized sample coordinates: dimensionless (u, v) ∈ [-1, 1], derived
  from sample center and radius/bounds for cross-sample comparison.
- Affine transforms: link ROI fine-stack coordinates to overview positions.
- Vector layers: GeoPackage geometries for samples, quadrants, ROI footprints.

Scientific integrity:
- Each sample remains independent; no fusion of raw stage coordinates.
- Targeted ROI chemistry is never extrapolated to unscanned overview areas.
- Physical coordinates are preserved alongside normalized coordinates.
"""

from .coordinates import (
    AffineTransform,
    LocalCoordinateSystem,
    NormalizedSampleGeometry,
    ROILinkageManifest,
)
from .raster_io import (
    GeoTIFFMetadata,
    write_geotiff_with_local_crs,
    write_local_affine_tiff,
    create_local_crs_wkt,
    create_sample_local_crs_wkt,
    write_overview_product,
    write_roi_product,
)
from .geotiff_products import (
    export_fine_stack_geotiff,
    export_overview_geotiff,
    export_overview_spectrum_geotiff,
)
from .vector_layers import (
    SampleFeature,
    QuadrantFeature,
    ROIFootprintFeature,
    SpatialFeatureVectorData,
    GISVectorLayer,
)
from .roi_manifest import ROILinkageManifestManager

__all__ = [
    "AffineTransform",
    "LocalCoordinateSystem",
    "NormalizedSampleGeometry",
    "ROILinkageManifest",
    "GeoTIFFMetadata",
    "write_geotiff_with_local_crs",
    "write_local_affine_tiff",
    "create_local_crs_wkt",
    "create_sample_local_crs_wkt",
    "write_overview_product",
    "write_roi_product",
    "export_overview_geotiff",
    "export_overview_spectrum_geotiff",
    "export_fine_stack_geotiff",
    "SampleFeature",
    "QuadrantFeature",
    "ROIFootprintFeature",
    "SpatialFeatureVectorData",
    "GISVectorLayer",
    "ROILinkageManifestManager",
]
