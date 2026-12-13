import os
import subprocess
import sys
from pathlib import Path

import h5py
import numpy as np
import xarray as xr


def test_quadrant_cli_on_synthetic_acquisitions(tmp_path: Path) -> None:
    for tile_index in range(2):
        tile = tmp_path / f"tile_{tile_index}"
        tile.mkdir()
        x_axis = np.arange(40, dtype=np.float64) + tile_index * 39
        x = np.tile(x_axis, (4, 1))
        x[1::2] = x[1::2, ::-1]
        y = np.repeat(np.arange(4, dtype=np.float64), 40)
        with h5py.File(tile / "scan.h5", "w") as h5:
            h5["hexapod_waves/x"] = x.ravel()
            h5["hexapod_waves/y"] = y
        profile = (200 + 100 * np.sin(np.arange(40) / 5)).astype("<u4")
        counts = np.zeros((4, 40, 256), dtype="<u4")
        counts[:, :, 0] = profile
        counts[1::2] = counts[1::2, ::-1]
        for detector in range(1, 5):
            counts.tofile(tile / f"sdd{detector}_0.bin")

    subprocess.run(
        [
            sys.executable,
            "-m",
            "transform_pipeline.quadrant_cli",
            str(tmp_path),
            "--no-save-cubes",
            "--no-comparison",
        ],
        check=True,
        capture_output=True,
        text=True,
        env=os.environ.copy(),
    )
    store = tmp_path / "stitched_output" / "mosaic.zarr"
    with xr.open_zarr(store, consolidated=True, chunks=None) as mosaic:
        assert mosaic.sizes["x"] == 79
        assert mosaic.sizes["y"] == 4
        assert "mosaic_counts_registered" not in mosaic
        assert np.isfinite(mosaic.mosaic_total_counts_registered.values).any()
