import numpy as np
import pytest

from transform_pipeline.xanes.normalization_diagnostics import (
    EnergyWindow,
    _linear_fit_cube,
    _window_indices,
)


def test_window_indices_include_bounds():
    energy = np.array([270.0, 271.0, 272.0, 273.0, 274.0, 275.0])
    assert _window_indices(energy, EnergyWindow("test", 270, 274)).tolist() == [
        0,
        1,
        2,
        3,
        4,
    ]


def test_linear_fit_recovers_slope_and_intercept():
    energy = np.array([270.0, 271.0, 272.0, 273.0])
    data = (2 * energy[:, None, None] + 5) * np.ones((4, 2, 3))
    slope, intercept, rms = _linear_fit_cube(energy, data, np.arange(4))
    assert np.allclose(slope, 2)
    assert np.allclose(intercept, 5)
    assert np.allclose(rms, 0)


def test_selected_normalization_candidate_is_data_supported():
    from transform_pipeline.xanes.normalization_diagnostics import (
        SELECTED_POST_EDGE,
        SELECTED_PRE_EDGE,
    )

    assert SELECTED_PRE_EDGE.name == "pre_270_274"
    assert SELECTED_POST_EDGE.name == "post_305_312"


@pytest.mark.parametrize("output_relation", ["same", "child", "parent"])
def test_normalization_rejects_overlapping_source_and_output(tmp_path, output_relation):
    from transform_pipeline.xanes.normalization import derive_normalized_xanes

    source = tmp_path / "source.zarr"
    source.mkdir()
    marker = source / "marker"
    marker.write_text("keep", encoding="utf-8")
    output = {"same": source, "child": source / "nested", "parent": tmp_path}[
        output_relation
    ]
    with pytest.raises(ValueError, match="must not overlap"):
        derive_normalized_xanes(source, output, overwrite=True)
    assert marker.read_text(encoding="utf-8") == "keep"


def test_normalization_does_not_replace_output_when_source_invalid(tmp_path):
    from transform_pipeline.xanes.normalization import derive_normalized_xanes

    output = tmp_path / "output.zarr"
    output.mkdir()
    marker = output / "marker"
    marker.write_text("keep", encoding="utf-8")
    with pytest.raises(FileNotFoundError):
        derive_normalized_xanes(tmp_path / "missing.zarr", output, overwrite=True)
    assert marker.read_text(encoding="utf-8") == "keep"
