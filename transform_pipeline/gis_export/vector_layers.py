"""GeoPackage vector layer schema for multiscale sample metadata and geometries."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import asdict, dataclass
from pathlib import Path

import numpy as np

try:
    import geopandas as gpd
    from shapely.geometry import Point, Polygon, box

    HAS_GEOPANDAS = True
except ImportError:
    HAS_GEOPANDAS = False


@dataclass
class SampleFeature:
    """Vector feature for a single sample in GeoPackage."""

    sample_id: str
    treatment: str
    replicate: int
    scan_date: str
    center_x_mm: float
    center_y_mm: float
    diameter_mm: float | None = None
    overview_path: str = ""
    quality_status: str = "valid"
    notes: str = ""

    def to_point_geometry(self) -> Point:
        """Create Point geometry at sample center."""
        return Point(self.center_x_mm, self.center_y_mm)


@dataclass
class QuadrantFeature:
    """Vector feature for a quadrant footprint."""

    sample_id: str
    quadrant_id: str
    x_min_mm: float
    x_max_mm: float
    y_min_mm_mm: float
    y_max_mm: float
    acquisition_energy_ev: float | None = None
    notes: str = ""

    def to_polygon_geometry(self) -> Polygon:
        """Create Polygon geometry from bounds."""
        return box(self.x_min_mm, self.y_min_mm_mm, self.x_max_mm, self.y_max_mm)


@dataclass
class ROIFootprintFeature:
    """Vector feature for a targeted ROI footprint on overview."""

    sample_id: str
    roi_id: str
    stack_id: str
    parent_quadrant: str | None
    x_min_mm: float
    x_max_mm: float
    y_min_mm: float
    y_max_mm: float
    energy_min_ev: float
    energy_max_ev: float
    energy_count: int
    selection_basis: str = ""
    notes: str = ""

    def to_polygon_geometry(self) -> Polygon:
        """Create Polygon geometry from bounds."""
        return box(self.x_min_mm, self.y_min_mm, self.x_max_mm, self.y_max_mm)


@dataclass
class SpatialFeatureVectorData:
    """Vector data for spatial patterns detected in overview scans."""

    sample_id: str
    feature_id: str
    feature_class: str
    area_mm2: float
    distance_to_center_mm: float
    normalized_radius: float
    azimuth_deg: float | None = None
    mean_intensity: float | None = None
    roi_scanned: bool = False
    notes: str = ""

    def to_point_geometry(self, center_x: float, center_y: float) -> Point:
        """Create Point geometry at feature centroid.

        Args:
            center_x: Sample center X.
            center_y: Sample center Y.
        """
        x = center_x + self.distance_to_center_mm * np.cos(
            np.radians(self.azimuth_deg or 0)
        )
        y = center_y + self.distance_to_center_mm * np.sin(
            np.radians(self.azimuth_deg or 0)
        )
        return Point(x, y)


class GISVectorLayer:
    """Manager for GeoPackage vector layer I/O."""

    def __init__(self):
        """Initialize vector layer manager."""
        if not HAS_GEOPANDAS:
            raise ImportError("geopandas and shapely are required for GeoPackage I/O")

    @staticmethod
    def create_samples_layer(
        samples: Sequence[SampleFeature],
        crs: str | None = None,
    ) -> gpd.GeoDataFrame:
        """Create GeoDataFrame for samples layer.

        Args:
            samples: Sequence of SampleFeature objects.
            crs: CRS WKT or authority string (optional; default None).

        Returns:
            GeoDataFrame with Point geometries at sample centers.
        """
        data = [asdict(s) for s in samples]
        geometries = [s.to_point_geometry() for s in samples]
        gdf = gpd.GeoDataFrame(data, geometry=geometries, crs=crs)
        return gdf

    @staticmethod
    def create_quadrants_layer(
        quadrants: Sequence[QuadrantFeature],
        crs: str | None = None,
    ) -> gpd.GeoDataFrame:
        """Create GeoDataFrame for quadrants layer.

        Args:
            quadrants: Sequence of QuadrantFeature objects.
            crs: CRS WKT or authority string (optional; default None).

        Returns:
            GeoDataFrame with Polygon geometries for quadrant footprints.
        """
        data = [asdict(q) for q in quadrants]
        geometries = [q.to_polygon_geometry() for q in quadrants]
        gdf = gpd.GeoDataFrame(data, geometry=geometries, crs=crs)
        return gdf

    @staticmethod
    def create_roi_footprints_layer(
        roi_footprints: Sequence[ROIFootprintFeature],
        crs: str | None = None,
    ) -> gpd.GeoDataFrame:
        """Create GeoDataFrame for ROI footprints layer.

        Args:
            roi_footprints: Sequence of ROIFootprintFeature objects.
            crs: CRS WKT or authority string (optional; default None).

        Returns:
            GeoDataFrame with Polygon geometries for ROI locations on overview.
        """
        data = [asdict(r) for r in roi_footprints]
        geometries = [r.to_polygon_geometry() for r in roi_footprints]
        gdf = gpd.GeoDataFrame(data, geometry=geometries, crs=crs)
        return gdf

    @staticmethod
    def create_spatial_features_layer(
        features: Sequence[SpatialFeatureVectorData],
        sample_centers: dict[str, tuple[float, float]],
        crs: str | None = None,
    ) -> gpd.GeoDataFrame:
        """Create GeoDataFrame for spatial features layer.

        Args:
            features: Sequence of SpatialFeatureVectorData objects.
            sample_centers: Mapping sample_id -> (center_x_mm, center_y_mm).
            crs: CRS WKT or authority string (optional; default None).

        Returns:
            GeoDataFrame with Point geometries at feature centroids.
        """
        data = [asdict(f) for f in features]
        geometries = [
            f.to_point_geometry(
                sample_centers[f.sample_id][0],
                sample_centers[f.sample_id][1],
            )
            for f in features
        ]
        gdf = gpd.GeoDataFrame(data, geometry=geometries, crs=crs)
        return gdf

    @staticmethod
    def write_geopackage(
        path: Path,
        layers: dict[str, gpd.GeoDataFrame],
        overwrite: bool = False,
    ) -> None:
        """Write multiple vector layers to GeoPackage.

        Args:
            path: Output .gpkg file path.
            layers: Mapping layer_name -> GeoDataFrame.
            overwrite: If False, raise error if file exists.
        """
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)

        if path.exists() and not overwrite:
            raise FileExistsError(
                f"{path} already exists; use overwrite=True to replace"
            )

        # GeoPackage driver in geopandas
        for layer_name, gdf in layers.items():
            if layer_name == list(layers.keys())[0]:
                # First layer: create new file
                gdf.to_file(path, driver="GPKG", layer=layer_name, index=False)
            else:
                # Subsequent layers: append to existing file
                gdf.to_file(path, driver="GPKG", layer=layer_name, index=False)

        print(f"Wrote GeoPackage: {path}")
        for layer_name in layers.keys():
            print(f"  Layer: {layer_name}")

    @staticmethod
    def read_geopackage(
        path: Path, layer: str | None = None
    ) -> gpd.GeoDataFrame | dict[str, gpd.GeoDataFrame]:
        """Read GeoPackage layers.

        Args:
            path: Input .gpkg file path.
            layer: Specific layer name, or None to read all layers.

        Returns:
            Single GeoDataFrame (if layer specified) or dict of GeoDataFrames.
        """
        path = Path(path)

        if layer is None:
            # Read all layers
            layers = {}
            for layer_name in gpd.list_layers(path)["name"]:
                layers[layer_name] = gpd.read_file(path, layer=layer_name)
            return layers
        else:
            return gpd.read_file(path, layer=layer)
