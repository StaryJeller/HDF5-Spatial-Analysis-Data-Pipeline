import numpy as np

from transform_pipeline.transforms.registration import (
    _reference_for_odd_row,
    apply_subpixel_registration,
    measure_subpixel_shifts,
)


def make_shifted_raster(rows: int, columns: int) -> np.ndarray:
    x = np.arange(columns, dtype=np.float64)
    raster = np.empty((rows, columns), dtype=np.float64)
    for row in range(rows):
        base = np.exp(-0.5 * ((x - 11.0) / 3.0) ** 2) + 0.2 * np.sin(x / 2.0)
        raster[row] = np.interp(x - (0.5 if row % 2 else 0.0), x, base, left=0, right=0)
    return raster


def test_even_height_measurement_includes_terminal_odd_row() -> None:
    raster = make_shifted_raster(24, 24)
    shifts = measure_subpixel_shifts(raster, edge_margin=4)
    assert [item.row for item in shifts] == list(range(1, 24, 2))
    assert shifts[-1].row == 23


def test_terminal_odd_row_uses_previous_even_row() -> None:
    raster = np.arange(24 * 24, dtype=np.float64).reshape(24, 24)
    np.testing.assert_array_equal(_reference_for_odd_row(raster, 23), raster[22])


def test_even_height_cube_registers_without_key_error() -> None:
    raster = make_shifted_raster(24, 24)
    cube = np.repeat(raster[:, :, None], 4, axis=2).astype(np.float32)
    shifts = measure_subpixel_shifts(raster, edge_margin=4)
    result = apply_subpixel_registration(cube, shifts)
    assert result.cube.shape == (24, 24, 4)
    assert result.validity_mask.shape == (24, 24)


def test_existing_odd_height_behavior_still_ends_at_last_odd_row() -> None:
    raster = make_shifted_raster(25, 24)
    shifts = measure_subpixel_shifts(raster, edge_margin=4)
    assert [item.row for item in shifts] == list(range(1, 25, 2))
    assert shifts[-1].row == 23
