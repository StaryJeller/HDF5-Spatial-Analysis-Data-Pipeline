from pathlib import Path

import numpy as np
from PIL import Image

from transform_pipeline.io.writers.tiff import (
    make_uint8_preview,
    write_side_by_side_comparison,
)


def test_side_by_side_comparison(tmp_path: Path) -> None:
    original = np.arange(48, dtype=np.float32).reshape(6, 8)
    corrected = original.copy()
    corrected[:, 1:] = original[:, :-1]
    corrected[:, 0] = np.nan
    validity_mask = np.isfinite(corrected)
    output_path = tmp_path / "comparison.png"

    low, high = write_side_by_side_comparison(
        path=output_path,
        original_image=original,
        corrected_image=corrected,
        corrected_validity_mask=validity_mask,
    )

    assert output_path.is_file()
    assert high > low
    with Image.open(output_path) as image:
        assert image.mode == "L"
        assert image.size == (18, 34)


def test_constant_preview_preserves_validity_mask() -> None:
    image = np.full((2, 2), 5.0)
    mask = np.array([[True, False], [True, True]])
    np.testing.assert_array_equal(
        make_uint8_preview(image, mask), [[255, 0], [255, 255]]
    )


def test_comparison_supports_constant_images(tmp_path: Path) -> None:
    image = np.full((2, 2), 5.0)
    output = tmp_path / "constant.png"
    assert write_side_by_side_comparison(output, image, image, np.ones_like(image)) == (
        5.0,
        5.0,
    )
    assert output.is_file()
