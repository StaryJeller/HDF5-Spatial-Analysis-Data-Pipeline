import csv
from pathlib import Path

import numpy as np
import xarray as xr

from transform_pipeline.xanes.diagnostics import (
    aggregate_detector_spectra,
    collect_registration_quality,
    write_energy_contact_sheet,
)


def make_dataset() -> xr.Dataset:
    energies = np.array([270.0, 271.0])
    detectors = np.array(["sdd1_0", "sdd2_0"])
    counts = np.ones((2, 2, 3, 4, 5), dtype=np.float32)
    masks = np.ones((2, 2, 3, 4), dtype=bool)
    masks[1, 1, 0, 0] = False
    return xr.Dataset(
        {
            "detector_counts_registered": (
                ("incident_energy", "detector", "y", "x", "detector_channel"),
                counts,
            ),
            "detector_validity_mask": (
                ("incident_energy", "detector", "y", "x"),
                masks,
            ),
            "combined_total_counts_registered": (
                ("incident_energy", "y", "x"),
                np.ones((2, 3, 4), dtype=np.float32),
            ),
            "combined_validity_mask": (
                ("incident_energy", "y", "x"),
                np.ones((2, 3, 4), dtype=bool),
            ),
        },
        coords={
            "incident_energy": energies,
            "detector": detectors,
            "y": np.arange(3),
            "x": np.arange(4),
            "detector_channel": np.arange(5),
        },
    )


def write_shift(path: Path, shift: float, gain: float) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream)
        writer.writerow(
            [
                "row",
                "raw_shift",
                "smoothed_shift",
                "peak_correlation",
                "zero_correlation",
                "correlation_gain",
            ]
        )
        writer.writerow([1, shift, shift, 0.9, 0.9 - gain, gain])
        writer.writerow([3, shift, shift, 0.8, 0.8 - gain, gain])


def test_quality_flags_boundary_and_gain(tmp_path: Path) -> None:
    dataset = make_dataset()
    for energy in (270.0, 271.0):
        write_shift(
            tmp_path / f"{energy:07.2f}eV" / "sdd1_0_subpixel_shifts.csv", 1.96, 0.1
        )
        write_shift(
            tmp_path / f"{energy:07.2f}eV" / "sdd2_0_subpixel_shifts.csv", 0.2, -0.01
        )
    records = collect_registration_quality(dataset, tmp_path)
    assert len(records) == 4
    assert records[0]["boundary_hit_count"] == 2
    assert "boundary_shift" in records[0]["warning_flags"]
    assert records[1]["nonpositive_gain_count"] == 2
    assert "nonpositive_gain" in records[1]["warning_flags"]


def test_aggregate_spectra_respect_validity_mask() -> None:
    dataset = make_dataset()
    channels, spectra = aggregate_detector_spectra(dataset)
    assert channels.tolist() == [0, 1, 2, 3, 4]
    assert spectra.shape == (2, 5)
    assert np.all(spectra[0] == 24)
    assert np.all(spectra[1] == 23)


def test_energy_contact_sheet_enlarges_pixels_without_changing_aspect(
    tmp_path: Path,
) -> None:
    from PIL import Image

    path = write_energy_contact_sheet(make_dataset(), tmp_path / "contact.png")
    with Image.open(path) as image:
        assert image.size == (84, 52)


def test_energy_contact_sheet_rejects_nonpositive_scale(tmp_path: Path) -> None:
    import pytest

    with pytest.raises(ValueError, match="positive integer"):
        write_energy_contact_sheet(
            make_dataset(), tmp_path / "contact.png", scale_factor=0
        )
