import json
from pathlib import Path

import numpy as np
import pytest
import xarray as xr

from transform_pipeline.stitching import build_stitch_plan, stitch_canonical_stores


def make_tile(path: Path, x, y, value: float, include_spectral=True):
    x = np.asarray(x, dtype=float)
    y = np.asarray(y, dtype=float)
    channel = np.arange(3, dtype=np.int32)
    total = np.full((y.size, x.size), value, dtype=np.float32)
    variables = {
        "combined_total_counts_registered": (("y", "x"), total),
        "combined_validity_mask": (("y", "x"), np.ones_like(total, dtype=bool)),
    }
    if include_spectral:
        variables["combined_counts_registered"] = (
            ("y", "x", "channel"),
            np.repeat(total[:, :, None], 3, axis=2),
        )
    ds = xr.Dataset(variables, coords={"y": y, "x": x, "channel": channel})
    ds.to_zarr(path, mode="w", consolidated=True, zarr_format=2)


def test_coordinate_plan_and_mean_overlap(tmp_path: Path):
    first = tmp_path / "tile_a" / "canonical_sgm.zarr"
    first.parent.mkdir()
    second = tmp_path / "tile_b" / "canonical_sgm.zarr"
    second.parent.mkdir()
    make_tile(first, [0, 1, 2], [0, 1], 2.0)
    make_tile(second, [2, 3, 4], [0, 1], 4.0)
    plan = build_stitch_plan([first, second])
    assert plan.x.tolist() == [0, 1, 2, 3, 4]
    assert [(p.x_start, p.x_stop) for p in plan.placements] == [(0, 3), (2, 5)]

    output = tmp_path / "mosaic.zarr"
    stitch_canonical_stores([first, second], output, "mean", True, overwrite=True)
    ds = xr.open_zarr(output, consolidated=True, chunks=None)
    try:
        np.testing.assert_allclose(
            ds.mosaic_total_counts_registered.values, [[2, 2, 3, 4, 4], [2, 2, 3, 4, 4]]
        )
        assert ds.overlap_count.values[0].tolist() == [1, 1, 2, 1, 1]
        assert ds.source_tile_index.values[0].tolist() == [0, 0, 0, 1, 1]
        assert ds.mosaic_counts_registered.shape == (2, 5, 3)
    finally:
        ds.close()


def test_first_policy_keeps_first_overlap(tmp_path: Path):
    first = tmp_path / "a.zarr"
    second = tmp_path / "b.zarr"
    make_tile(first, [0, 1], [0, 1], 5.0, False)
    make_tile(second, [1, 2], [0, 1], 9.0, False)
    output = tmp_path / "first.zarr"
    stitch_canonical_stores([first, second], output, "first", False, overwrite=True)
    ds = xr.open_zarr(output, consolidated=True, chunks=None)
    try:
        np.testing.assert_allclose(
            ds.mosaic_total_counts_registered.values, [[5, 5, 9], [5, 5, 9]]
        )
    finally:
        ds.close()


def test_stitch_rejects_output_overlapping_input(tmp_path: Path):
    first = tmp_path / "a.zarr"
    second = tmp_path / "b.zarr"
    make_tile(first, [0, 1], [0, 1], 1)
    make_tile(second, [1, 2], [0, 1], 2)
    with pytest.raises(ValueError, match="must not overlap"):
        stitch_canonical_stores([first, second], first, overwrite=True)
    assert first.is_dir()


def test_stitch_preserves_existing_output_when_input_invalid(tmp_path: Path):
    output = tmp_path / "output.zarr"
    output.mkdir()
    marker = output / "marker"
    marker.write_text("keep", encoding="utf-8")
    with pytest.raises(FileNotFoundError):
        stitch_canonical_stores(
            [tmp_path / "missing1", tmp_path / "missing2"], output, overwrite=True
        )
    assert marker.read_text(encoding="utf-8") == "keep"


def test_stitch_manifest_records_grid_snap(tmp_path: Path):
    first, second = tmp_path / "a.zarr", tmp_path / "b.zarr"
    make_tile(first, [0, 1], [0, 1], 1, False)
    make_tile(second, [1.25, 2.25], [0, 1], 2, False)
    _, manifest_path, _ = stitch_canonical_stores(
        [first, second], tmp_path / "output.zarr"
    )
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert manifest["tiles"][1]["x_snap_residual"] == pytest.approx(0.25)
    assert manifest["tiles"][1]["x_snap_fraction"] == pytest.approx(0.25)


def test_stitch_uses_quadrant_names_as_tile_labels(tmp_path: Path):
    stores = []
    for name, x in [("190607_NCoT_19_SW", [0, 1]), ("192137_NCoT_19_SE", [1, 2])]:
        store = tmp_path / name / "prototype_output" / "canonical_sgm.zarr"
        store.parent.mkdir(parents=True)
        make_tile(store, x, [0, 1], 1, False)
        stores.append(store)
    output, manifest_path, _ = stitch_canonical_stores(stores, tmp_path / "mosaic.zarr")
    with xr.open_zarr(output, consolidated=True, chunks=None) as mosaic:
        assert mosaic.tile.values.tolist() == ["190607_NCoT_19_SW", "192137_NCoT_19_SE"]
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert [tile["tile_id"] for tile in manifest["tiles"]] == [
        "190607_NCoT_19_SW",
        "192137_NCoT_19_SE",
    ]


def test_stitch_preserves_output_when_grid_dimensions_are_invalid(tmp_path: Path):
    first, second = tmp_path / "a.zarr", tmp_path / "b.zarr"
    make_tile(first, [0, 1], [0, 1], 1, False)
    make_tile(second, [1, 2], [0, 1], 2, False)
    with xr.open_zarr(second, consolidated=True, chunks=None) as dataset:
        invalid = dataset.transpose("x", "y", "channel")
        invalid.load()
    invalid.to_zarr(second, mode="w", consolidated=True, zarr_format=2)
    invalid.close()
    output = tmp_path / "output.zarr"
    output.mkdir()
    marker = output / "marker"
    marker.write_text("keep", encoding="utf-8")
    with pytest.raises(ValueError, match="must match the Y/X grid"):
        stitch_canonical_stores([first, second], output, overwrite=True)
    assert marker.read_text(encoding="utf-8") == "keep"


def test_stitch_cleans_temporary_files_when_preview_fails(tmp_path: Path, monkeypatch):
    first, second = tmp_path / "a.zarr", tmp_path / "b.zarr"
    make_tile(first, [0, 1], [0, 1], 1, False)
    make_tile(second, [1, 2], [0, 1], 2, False)

    def fail_preview(*args):
        raise RuntimeError("preview failed")

    monkeypatch.setattr(
        "transform_pipeline.stitching.mosaic._write_preview", fail_preview
    )
    with pytest.raises(RuntimeError, match="preview failed"):
        stitch_canonical_stores([first, second], tmp_path / "output.zarr")
    assert not list(tmp_path.glob("stitch_*"))


def test_stitch_checks_spectral_inputs_before_replacing_output(tmp_path: Path):
    first, second = tmp_path / "a.zarr", tmp_path / "b.zarr"
    make_tile(first, [0, 1], [0, 1], 1, True)
    make_tile(second, [1, 2], [0, 1], 2, False)
    output = tmp_path / "output.zarr"
    output.mkdir()
    marker = output / "marker"
    marker.write_text("keep", encoding="utf-8")
    with pytest.raises(ValueError, match="lacks combined_counts_registered"):
        stitch_canonical_stores(
            [first, second], output, include_spectral=True, overwrite=True
        )
    assert marker.read_text(encoding="utf-8") == "keep"
