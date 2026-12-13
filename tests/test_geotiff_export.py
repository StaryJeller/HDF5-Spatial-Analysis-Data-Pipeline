from pathlib import Path

import numpy as np
import pytest
import rasterio
import xarray as xr
from rasterio.transform import Affine

from transform_pipeline.gis_export.coordinates import AffineTransform
from transform_pipeline.gis_export.geotiff_products import (
    _north_up_raster,
    _regular_axis_spacing,
    export_fine_stack_geotiff,
    export_overview_geotiff,
    export_overview_spectrum_geotiff,
)
from transform_pipeline.gis_export.raster_io import (
    GeoTIFFMetadata,
    create_sample_local_crs_wkt,
    write_geotiff_with_local_crs,
)


def test_write_multiband_geotiff_has_crs_transform_and_band_metadata(
    tmp_path: Path,
) -> None:
    path = tmp_path / "stack.tif"
    data = np.arange(24, dtype=np.float32).reshape(2, 3, 4)
    transform = AffineTransform(0.25, 0, 0, -0.5, 1, 3)
    metadata = GeoTIFFMetadata(
        affine_transform=transform,
        crs_wkt=create_sample_local_crs_wkt("sample_1"),
        units="mm",
        description="Test fine stack",
    )

    write_geotiff_with_local_crs(
        path,
        data,
        metadata,
        dataset_tags={"product_type": "test_stack"},
        band_descriptions=("270.00 eV", "271.00 eV"),
        band_tags=(
            {"incident_energy_eV": "270"},
            {"incident_energy_eV": "271"},
        ),
    )

    with rasterio.open(path) as dataset:
        assert dataset.driver == "GTiff"
        assert dataset.count == 2
        assert dataset.transform == Affine.from_gdal(*transform.to_gdal_geotransform())
        assert dataset.crs is not None
        assert "sample_1_sample_local_mm" in dataset.crs.to_wkt()
        assert "0.001" in dataset.crs.to_wkt()
        assert dataset.crs.linear_units == "millimetre"
        assert dataset.crs.linear_units_factor == ("millimetre", 0.001)
        assert dataset.block_shapes == [(128, 128), (128, 128)]
        assert dataset.descriptions == ("270.00 eV", "271.00 eV")
        assert dataset.tags()["product_type"] == "test_stack"
        assert dataset.tags()["coordinate_units"] == "mm"
        assert dataset.tags(2)["incident_energy_eV"] == "271"
        np.testing.assert_array_equal(dataset.read(), data)


def test_north_up_raster_flips_ascending_y_and_uses_pixel_edges() -> None:
    data = np.arange(6, dtype=np.float32).reshape(2, 3)
    validity = np.ones_like(data, dtype=bool)

    output, output_validity, transform = _north_up_raster(
        data,
        validity,
        np.array([0.5, 1.5, 2.5]),
        np.array([10.5, 11.5]),
    )

    np.testing.assert_array_equal(output, [[3, 4, 5], [0, 1, 2]])
    assert output_validity.all()
    assert transform == AffineTransform(1, 0, 0, -1, 0, 12)


def test_irregular_axis_is_rejected() -> None:
    with pytest.raises(ValueError, match="irregular"):
        _regular_axis_spacing(np.array([0.0, 1.0, 2.2]), "x")


def test_write_geotiff_rejects_mismatched_band_descriptions(tmp_path: Path) -> None:
    metadata = GeoTIFFMetadata(
        affine_transform=AffineTransform(1, 0, 0, -1, 0, 2),
        crs_wkt=create_sample_local_crs_wkt("sample_1"),
    )
    with pytest.raises(ValueError, match="one entry per raster band"):
        write_geotiff_with_local_crs(
            tmp_path / "bad.tif",
            np.ones((2, 2, 2), dtype=np.float32),
            metadata,
            band_descriptions=("only one",),
        )


def test_export_overview_and_canonical_fine_stack(tmp_path: Path) -> None:
    overview_store = tmp_path / "overview.zarr"
    overview = xr.Dataset(
        data_vars={
            "mosaic_total_counts_registered": (
                ("y", "x"),
                np.array([[1, 2, 3], [4, 5, 6]], dtype=np.float32),
            ),
            "mosaic_validity_mask": (
                ("y", "x"),
                np.array([[True, True, True], [True, False, True]]),
            ),
        },
        coords={"x": [10.5, 11.5, 12.5], "y": [19.5, 20.5]},
    )
    overview.to_zarr(overview_store, consolidated=True, zarr_format=2)
    overview.close()

    fine_store = tmp_path / "canonical_xanes_stack.zarr"
    detector_counts = np.array(
        [
            [
                np.full((2, 3), 1000, dtype=np.float32),
                [[1, 2, 3], [4, 5, 6]],
            ],
            [
                np.full((2, 3), 2000, dtype=np.float32),
                [[7, 8, 9], [10, 11, 12]],
            ],
        ],
        dtype=np.float32,
    )
    detector_validity = np.ones((2, 2, 2, 3), dtype=bool)
    detector_validity[1, 1, 0, 2] = False
    fine_stack = xr.Dataset(
        data_vars={
            "detector_total_counts_registered": (
                ("incident_energy", "detector", "y", "x"),
                detector_counts,
            ),
            "detector_validity_mask": (
                ("incident_energy", "detector", "y", "x"),
                detector_validity,
            ),
        },
        coords={
            "incident_energy": (
                "incident_energy",
                [270.0, 271.0],
                {"source": "acquisition directory name"},
            ),
            "detector": ["sdd2_0", "sdd3_0"],
            "detector_channel": [23, 24, 25, 26],
            "x": [10.5, 11.5, 12.5],
            "y": [19.5, 20.5],
        },
    )
    fine_stack.to_zarr(fine_store, consolidated=True, zarr_format=2)
    fine_stack.close()

    overview_path = export_overview_geotiff(
        overview_store,
        sample_id="overview",
        incident_energy_ev=600.0,
    )
    overview_without_energy = export_overview_geotiff(
        overview_store,
        output_path=tmp_path / "overview_without_energy.tif",
        sample_id="overview",
    )
    fine_path = export_fine_stack_geotiff(fine_store, sample_id="fine_stack")

    with rasterio.open(overview_path) as raster:
        np.testing.assert_array_equal(
            raster.read(1),
            [[4, -9999, 6], [1, 2, 3]],
        )
        assert raster.tags()["sample_id"] == "overview"
        assert raster.tags()["crs_status"] == (
            "synthetic projected compatibility CRS; not geodetic"
        )
        assert raster.tags()["coordinate_units_status"] == (
            "millimetres assumed; not read from source"
        )
        assert raster.tags()["incident_energy_eV"] == "600"
        assert raster.tags()["incident_energy_source"] == "operator-provided"
        assert raster.count == 1
        assert raster.descriptions == ("Incident energy 600.00 eV",)
        assert raster.tags(1)["incident_energy_eV"] == "600"
        assert raster.tags(1)["value_units"] == "counts"

    with rasterio.open(overview_without_energy) as raster:
        assert "incident_energy_eV" not in raster.tags()
        assert raster.descriptions == (None,)

    with rasterio.open(fine_path) as raster:
        np.testing.assert_array_equal(
            raster.read(),
            [
                [[4, 5, 6], [1, 2, 3]],
                [[10, 11, 12], [7, 8, -9999]],
            ],
        )
        assert raster.count == 2
        assert raster.descriptions == (
            "Incident energy 270.00 eV",
            "Incident energy 271.00 eV",
        )
        assert raster.tags()["source_detector"] == "sdd3_0"
        assert raster.tags()["channel_integration"] == "sum over 4 detector channels"
        assert raster.tags()["incident_energy_source"] == "acquisition directory name"
        assert raster.tags(2)["incident_energy_eV"] == "271"


def test_fine_stack_does_not_confuse_sdd30_with_sdd3(tmp_path: Path) -> None:
    store = tmp_path / "stack.zarr"
    dataset = xr.Dataset(
        {
            "detector_total_counts_registered": (
                ("incident_energy", "detector", "y", "x"),
                np.ones((1, 1, 2, 2), dtype=np.float32),
            ),
            "detector_validity_mask": (
                ("incident_energy", "detector", "y", "x"),
                np.ones((1, 1, 2, 2), dtype=bool),
            ),
        },
        coords={
            "incident_energy": [270.0],
            "detector": ["sdd30_0"],
            "detector_channel": [0],
            "x": [0, 1],
            "y": [0, 1],
        },
    )
    dataset.to_zarr(store, consolidated=True, zarr_format=2)
    dataset.close()
    with pytest.raises(ValueError, match="exactly one SDD3"):
        export_fine_stack_geotiff(store, sample_id="sample")


def test_export_overview_rejects_invalid_incident_energy(tmp_path: Path) -> None:
    overview_store = tmp_path / "overview.zarr"
    overview = xr.Dataset(
        data_vars={
            "mosaic_total_counts_registered": (
                ("y", "x"),
                np.ones((2, 2), dtype=np.float32),
            ),
            "mosaic_validity_mask": (
                ("y", "x"),
                np.ones((2, 2), dtype=bool),
            ),
        },
        coords={"x": [0.5, 1.5], "y": [0.5, 1.5]},
    )
    overview.to_zarr(overview_store, consolidated=True, zarr_format=2)
    overview.close()

    with pytest.raises(ValueError, match="finite positive"):
        export_overview_geotiff(
            overview_store,
            sample_id="overview",
            incident_energy_ev=float("nan"),
        )


def test_export_spectral_overview_as_channel_bands(tmp_path: Path) -> None:
    source_store = tmp_path / "mosaic_spectral.zarr"
    spectra = np.arange(18, dtype=np.float32).reshape(2, 3, 3)
    validity = np.array([[True, True, True], [True, False, True]])
    source = xr.Dataset(
        data_vars={
            "mosaic_counts_registered": (
                ("y", "x", "channel"),
                spectra,
            ),
            "mosaic_validity_mask": (("y", "x"), validity),
        },
        coords={
            "x": [10.5, 11.5, 12.5],
            "y": [19.5, 20.5],
            "channel": [23, 24, 25],
        },
    )
    source.to_zarr(source_store, consolidated=True, zarr_format=2)
    source.close()

    output = export_overview_spectrum_geotiff(
        source_store,
        sample_id="stitched_sample",
        acquisition_incident_energy_ev=600.0,
    )

    with rasterio.open(output) as raster:
        assert raster.count == 3
        assert raster.descriptions == (
            "SDD detector channel 23",
            "SDD detector channel 24",
            "SDD detector channel 25",
        )
        assert raster.tags()["band_axis"] == "detector_channel"
        assert raster.tags()["channel_energy_calibration"] == "none"
        assert raster.tags()["acquisition_incident_energy_eV"] == "600"
        assert raster.tags(2)["detector_channel"] == "24"
        assert raster.tags(2)["value_units"] == "counts"
        np.testing.assert_array_equal(
            raster.read(1),
            [[9, -9999, 15], [0, 3, 6]],
        )
