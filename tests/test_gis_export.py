"""Tests for GIS export coordinate systems, spatial metadata, and I/O."""

import tempfile
from pathlib import Path

import numpy as np
import pytest

from transform_pipeline.gis_export import (
    AffineTransform,
    LocalCoordinateSystem,
    NormalizedSampleGeometry,
    ROILinkageManifest,
    ROILinkageManifestManager,
)


class TestAffineTransform:
    """Test 2D affine transformation and inverse."""

    def test_identity_transform(self) -> None:
        t = AffineTransform(a11=1, a12=0, a21=0, a22=1, tx=0, ty=0)
        points = np.array([[1, 2], [3, 4]])
        result = t.apply(points)
        np.testing.assert_array_almost_equal(result, points)

    def test_translation_only(self) -> None:
        t = AffineTransform(a11=1, a12=0, a21=0, a22=1, tx=5, ty=10)
        points = np.array([[0, 0], [1, 1]])
        result = t.apply(points)
        expected = np.array([[5, 10], [6, 11]])
        np.testing.assert_array_almost_equal(result, expected)

    def test_scaling(self) -> None:
        t = AffineTransform(a11=2, a12=0, a21=0, a22=3, tx=0, ty=0)
        points = np.array([[1, 1], [2, 2]])
        result = t.apply(points)
        expected = np.array([[2, 3], [4, 6]])
        np.testing.assert_array_almost_equal(result, expected)

    def test_inverse_roundtrip(self) -> None:
        t = AffineTransform(a11=2, a12=0.5, a21=-0.5, a22=3, tx=5, ty=10)
        t_inv = t.inverse()
        points = np.array([[1, 2], [3, 4], [5, 6]])
        points_transformed = t.apply(points)
        points_recovered = t_inv.apply(points_transformed)
        np.testing.assert_array_almost_equal(points_recovered, points)

    def test_to_gdal_geotransform(self) -> None:
        t = AffineTransform(a11=1.0, a12=0.0, a21=0.0, a22=-1.0, tx=0.0, ty=100.0)
        gt = t.to_gdal_geotransform()
        expected = (0.0, 1.0, 0.0, 100.0, 0.0, -1.0)
        assert gt == expected


class TestLocalCoordinateSystem:
    """Test sample-local coordinate operations."""

    def test_instantiation(self) -> None:
        sys = LocalCoordinateSystem("S001", origin_x_mm=10.5, origin_y_mm=20.3)
        assert sys.sample_id == "S001"
        assert sys.origin_x_mm == 10.5
        assert sys.origin_y_mm == 20.3
        assert sys.units == "mm"

    def test_distance_from_origin(self) -> None:
        sys = LocalCoordinateSystem("S001", origin_x_mm=0.0, origin_y_mm=0.0)
        points = np.array([[3, 4], [0, 0], [1, 1]])
        distances = sys.distance_from_origin(points)
        expected = np.array([5.0, 0.0, np.sqrt(2)])
        np.testing.assert_array_almost_equal(distances, expected)

    def test_translate_coordinates(self) -> None:
        sys = LocalCoordinateSystem("S001", origin_x_mm=0.0, origin_y_mm=0.0)
        points = np.array([[1, 2], [3, 4]])
        translated = sys.translate_coordinates(points, 10.0, 20.0)
        expected = np.array([[11, 22], [13, 24]])
        np.testing.assert_array_almost_equal(translated, expected)


class TestNormalizedSampleGeometry:
    """Test normalized sample coordinate transformations."""

    def test_circular_sample_normalization(self) -> None:
        geom = NormalizedSampleGeometry(
            sample_id="S001",
            center_x_mm=0.0,
            center_y_mm=0.0,
            radius_or_width_mm=10.0,
            geometry_type="circular",
        )
        points = np.array([[10, 0], [0, 10], [0, 0], [5, 0]])
        u_v = geom.sample_to_normalized(points)
        expected = np.array([[1, 0], [0, 1], [0, 0], [0.5, 0]])
        np.testing.assert_array_almost_equal(u_v, expected)

    def test_circular_roundtrip(self) -> None:
        geom = NormalizedSampleGeometry(
            sample_id="S001",
            center_x_mm=5.0,
            center_y_mm=10.0,
            radius_or_width_mm=20.0,
            geometry_type="circular",
        )
        points = np.array([[10, 15], [25, 10], [5, -10]])
        u_v = geom.sample_to_normalized(points)
        points_recovered = geom.normalized_to_sample(u_v)
        np.testing.assert_array_almost_equal(points_recovered, points)

    def test_elliptical_normalization(self) -> None:
        geom = NormalizedSampleGeometry(
            sample_id="S001",
            center_x_mm=0.0,
            center_y_mm=0.0,
            radius_or_width_mm=20.0,  # Half-width along u
            height_or_width_mm=10.0,  # Half-height along v
            geometry_type="elliptical",
        )
        points = np.array([[20, 0], [0, 10], [0, 0]])
        u_v = geom.sample_to_normalized(points)
        expected = np.array([[1, 0], [0, 1], [0, 0]])
        np.testing.assert_array_almost_equal(u_v, expected)

    def test_distance_to_edge_circular(self) -> None:
        geom = NormalizedSampleGeometry(
            sample_id="S001",
            center_x_mm=0.0,
            center_y_mm=0.0,
            radius_or_width_mm=10.0,
            geometry_type="circular",
        )
        points = np.array([[0, 0], [5, 0], [10, 0]])
        edge_dist = geom.distance_to_edge_mm(points)
        expected = np.array([10.0, 5.0, 0.0])
        np.testing.assert_array_almost_equal(edge_dist, expected)

    def test_normalized_geometry_validation(self) -> None:
        with pytest.raises(ValueError, match="geometry_type"):
            NormalizedSampleGeometry(
                sample_id="S001",
                center_x_mm=0.0,
                center_y_mm=0.0,
                radius_or_width_mm=10.0,
                geometry_type="invalid",
            )


class TestROILinkageManifest:
    """Test ROI linkage manifest serialization and projection."""

    def test_roi_to_dict_roundtrip(self) -> None:
        roi = ROILinkageManifest(
            roi_id="R001",
            sample_id="S001",
            parent_quadrant="SE",
            stack_id="synthetic_stack",
            stack_path="/data/synthetic_stack.zarr",
            x_min_mm=1.0,
            x_max_mm=2.0,
            y_min_mm=3.0,
            y_max_mm=4.0,
            energy_min_ev=270.0,
            energy_max_ev=320.0,
            energy_count=168,
            roi_selection_basis="intensity_percentile_75",
            prospective=False,
            acquisition_datetime="2026-05-09T02:51:07Z",
        )
        d = roi.to_dict()
        roi_recovered = ROILinkageManifest.from_dict(d)
        assert roi_recovered.roi_id == roi.roi_id
        assert roi_recovered.sample_id == roi.sample_id
        assert roi_recovered.prospective == roi.prospective

    def test_roi_bounds_in_normalized_coords(self) -> None:
        roi = ROILinkageManifest(
            roi_id="R001",
            sample_id="S001",
            parent_quadrant="SE",
            stack_id="synthetic_stack",
            stack_path="/data/stack.zarr",
            x_min_mm=-5.0,
            x_max_mm=5.0,
            y_min_mm=-5.0,
            y_max_mm=5.0,
            energy_min_ev=270.0,
            energy_max_ev=320.0,
            energy_count=168,
            roi_selection_basis="intensity_percentile_75",
            prospective=False,
            acquisition_datetime="2026-05-09T02:51:07Z",
        )
        geom = NormalizedSampleGeometry(
            sample_id="S001",
            center_x_mm=0.0,
            center_y_mm=0.0,
            radius_or_width_mm=10.0,
            geometry_type="circular",
        )
        bounds = roi.bounds_in_normalized_coords(geom)
        assert bounds["u_min"] == pytest.approx(-0.5)
        assert bounds["u_max"] == pytest.approx(0.5)
        assert bounds["v_min"] == pytest.approx(-0.5)
        assert bounds["v_max"] == pytest.approx(0.5)


class TestROILinkageManifestManager:
    """Test ROI manifest I/O and validation."""

    def test_write_and_read_manifest_csv(self) -> None:
        manifests = [
            ROILinkageManifest(
                roi_id="R001",
                sample_id="S001",
                parent_quadrant="SE",
                stack_id="synthetic_stack",
                stack_path="/data/stack.zarr",
                x_min_mm=1.0,
                x_max_mm=2.0,
                y_min_mm=3.0,
                y_max_mm=4.0,
                energy_min_ev=270.0,
                energy_max_ev=320.0,
                energy_count=168,
                roi_selection_basis="intensity_percentile_75",
                prospective=False,
                acquisition_datetime="2026-05-09T02:51:07Z",
            ),
            ROILinkageManifest(
                roi_id="R002",
                sample_id="S001",
                parent_quadrant="NW",
                stack_id="synthetic_stack_2",
                stack_path="/data/stack2.zarr",
                x_min_mm=10.0,
                x_max_mm=20.0,
                y_min_mm=10.0,
                y_max_mm=20.0,
                energy_min_ev=270.0,
                energy_max_ev=320.0,
                energy_count=168,
                roi_selection_basis="intensity_percentile_75",
                prospective=True,
                acquisition_datetime="2026-05-09T03:00:00Z",
            ),
        ]

        with tempfile.TemporaryDirectory() as tmpdir:
            csv_path = Path(tmpdir) / "roi_manifest.csv"
            ROILinkageManifestManager.write_manifest_csv(csv_path, manifests)
            assert csv_path.exists()

            recovered = ROILinkageManifestManager.read_manifest_csv(csv_path)
            assert len(recovered) == 2
            assert recovered[0].roi_id == "R001"
            assert recovered[1].prospective is True

    def test_group_by_sample(self) -> None:
        manifests = [
            ROILinkageManifest(
                roi_id="R001",
                sample_id="S001",
                parent_quadrant="SE",
                stack_id="synthetic_stack",
                stack_path="/data/stack.zarr",
                x_min_mm=1.0,
                x_max_mm=2.0,
                y_min_mm=3.0,
                y_max_mm=4.0,
                energy_min_ev=270.0,
                energy_max_ev=320.0,
                energy_count=168,
                roi_selection_basis="intensity_percentile_75",
                prospective=False,
                acquisition_datetime="2026-05-09T02:51:07Z",
            ),
            ROILinkageManifest(
                roi_id="R002",
                sample_id="S001",
                parent_quadrant="NW",
                stack_id="synthetic_stack_2",
                stack_path="/data/stack2.zarr",
                x_min_mm=10.0,
                x_max_mm=20.0,
                y_min_mm=10.0,
                y_max_mm=20.0,
                energy_min_ev=270.0,
                energy_max_ev=320.0,
                energy_count=168,
                roi_selection_basis="intensity_percentile_75",
                prospective=True,
                acquisition_datetime="2026-05-09T03:00:00Z",
            ),
            ROILinkageManifest(
                roi_id="R003",
                sample_id="S002",
                parent_quadrant="SE",
                stack_id="synthetic_stack_3",
                stack_path="/data/stack3.zarr",
                x_min_mm=1.0,
                x_max_mm=2.0,
                y_min_mm=3.0,
                y_max_mm=4.0,
                energy_min_ev=270.0,
                energy_max_ev=320.0,
                energy_count=168,
                roi_selection_basis="intensity_percentile_75",
                prospective=False,
                acquisition_datetime="2026-05-09T04:00:00Z",
            ),
        ]

        grouped = ROILinkageManifestManager.group_by_sample(manifests)
        assert len(grouped) == 2
        assert len(grouped["S001"]) == 2
        assert len(grouped["S002"]) == 1

    def test_validate_coverage(self) -> None:
        manifests = [
            ROILinkageManifest(
                roi_id="R001",
                sample_id="S001",
                parent_quadrant="SE",
                stack_id="synthetic_stack",
                stack_path="/data/stack.zarr",
                x_min_mm=1.0,
                x_max_mm=2.0,
                y_min_mm=3.0,
                y_max_mm=4.0,
                energy_min_ev=270.0,
                energy_max_ev=320.0,
                energy_count=168,
                roi_selection_basis="intensity_percentile_75",
                prospective=False,
                acquisition_datetime="2026-05-09T02:51:07Z",
            ),
            ROILinkageManifest(
                roi_id="R002",
                sample_id="S001",
                parent_quadrant="SE",
                stack_id="synthetic_stack_2",
                stack_path="/data/stack2.zarr",
                x_min_mm=10.0,
                x_max_mm=20.0,
                y_min_mm=10.0,
                y_max_mm=20.0,
                energy_min_ev=270.0,
                energy_max_ev=320.0,
                energy_count=168,
                roi_selection_basis="intensity_percentile_75",
                prospective=True,
                acquisition_datetime="2026-05-09T03:00:00Z",
            ),
        ]

        coverage = ROILinkageManifestManager.validate_coverage(manifests)
        assert coverage["S001"]["SE"] == 2
