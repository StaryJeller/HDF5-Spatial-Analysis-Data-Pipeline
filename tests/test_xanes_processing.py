from pathlib import Path

import h5py
import numpy as np
import pytest
import xarray as xr

from transform_pipeline.xanes.discovery import EnergyAcquisition
from transform_pipeline.xanes.processing import (
    _source_fingerprint,
    process_energy_stack,
)


def make_acquisition(root: Path, energy: float) -> EnergyAcquisition:
    directory = root / f"scan_{energy:.6f}eV"
    directory.mkdir()
    csv_file = directory / "mcc_flyer_0.csv"
    csv_file.write_text("data", encoding="utf-8")
    detector = directory / "sdd1_0.bin"
    detector.write_bytes(b"detector")
    return EnergyAcquisition(energy, 0, directory, csv_file, (detector,))


def write_existing_store(
    output: Path, h5_path: Path, acquisition: EnergyAcquisition
) -> None:
    dataset = xr.Dataset(
        {
            "source_fingerprint": (
                ("incident_energy",),
                np.asarray([_source_fingerprint(h5_path, acquisition)], dtype="U64"),
            )
        },
        coords={"incident_energy": [acquisition.incident_energy_ev]},
        attrs={"combination_mode": "sum"},
    )
    dataset.to_zarr(output, consolidated=True, zarr_format=2)
    dataset.close()
    shift_dir = (
        output.parent
        / "energy_detector_shifts"
        / (f"{acquisition.incident_energy_ev:07.2f}eV")
    )
    shift_dir.mkdir(parents=True, exist_ok=True)
    for detector in acquisition.detector_files:
        (shift_dir / f"{detector.stem}_subpixel_shifts.csv").write_text(
            "row,shift\n", encoding="utf-8"
        )


def test_resume_checks_sources_and_reuses_completed_energy(tmp_path: Path) -> None:
    h5_path = tmp_path / "example_stack_data.h5"
    h5_path.write_bytes(b"hdf5")
    acquisition = make_acquisition(tmp_path, 270)
    output = tmp_path / "output.zarr"
    write_existing_store(output, h5_path, acquisition)

    manifest = process_energy_stack(tmp_path, (acquisition,), output, resume=True)
    assert manifest["processed_this_run"] == []

    acquisition.detector_files[0].write_bytes(b"changed input")
    with pytest.raises(ValueError, match="do not match"):
        process_energy_stack(tmp_path, (acquisition,), output, resume=True)
    assert output.is_dir()


def test_resume_rejects_missing_earlier_energy_before_writing(tmp_path: Path) -> None:
    h5_path = tmp_path / "example_stack_data.h5"
    h5_path.write_bytes(b"hdf5")
    earlier = make_acquisition(tmp_path, 270)
    later = make_acquisition(tmp_path, 271)
    output = tmp_path / "output.zarr"
    write_existing_store(output, h5_path, later)

    with pytest.raises(ValueError, match="Cannot append an energy"):
        process_energy_stack(tmp_path, (earlier, later), output, resume=True)
    with xr.open_zarr(output, consolidated=True, chunks=None) as existing:
        assert existing.incident_energy.values.tolist() == [271]


def test_resume_rejects_missing_shift_table(tmp_path: Path) -> None:
    h5_path = tmp_path / "example_stack_data.h5"
    h5_path.write_bytes(b"hdf5")
    acquisition = make_acquisition(tmp_path, 270)
    output = tmp_path / "output.zarr"
    write_existing_store(output, h5_path, acquisition)
    shift = (
        tmp_path / "energy_detector_shifts" / "0270.00eV" / "sdd1_0_subpixel_shifts.csv"
    )
    shift.unlink()
    with pytest.raises(ValueError, match="Missing shift table"):
        process_energy_stack(tmp_path, (acquisition,), output, resume=True)


def test_stack_overwrite_rejects_input_directory(tmp_path: Path) -> None:
    acquisition = make_acquisition(tmp_path, 270)
    with pytest.raises(ValueError, match="must not contain"):
        process_energy_stack(tmp_path, (acquisition,), tmp_path, overwrite=True)
    assert acquisition.detector_files[0].is_file()


def test_stack_rejects_shift_directory_collisions(tmp_path: Path) -> None:
    (tmp_path / "example_stack_data.h5").write_bytes(b"hdf5")
    first = make_acquisition(tmp_path, 270.001)
    second = make_acquisition(tmp_path, 270.002)
    with pytest.raises(ValueError, match="collide at shift-table precision"):
        process_energy_stack(tmp_path, (first, second), tmp_path / "output.zarr")


def test_stack_rejects_sidecars_owned_by_another_store(tmp_path: Path) -> None:
    (tmp_path / "example_stack_data.h5").write_bytes(b"hdf5")
    acquisition = make_acquisition(tmp_path, 270)
    manifest = tmp_path / "xanes_stack_manifest.json"
    manifest.write_text(
        '{"output_store": "' + (tmp_path / "other.zarr").as_posix() + '"}',
        encoding="utf-8",
    )
    output = tmp_path / "output.zarr"
    output.mkdir()
    sentinel = output / "keep"
    sentinel.write_text("keep", encoding="utf-8")
    with pytest.raises(ValueError, match="another XANES store"):
        process_energy_stack(tmp_path, (acquisition,), output, overwrite=True)
    assert sentinel.read_text(encoding="utf-8") == "keep"


def test_stack_rejects_unclaimed_shift_tables(tmp_path: Path) -> None:
    (tmp_path / "example_stack_data.h5").write_bytes(b"hdf5")
    acquisition = make_acquisition(tmp_path, 270)
    shift_root = tmp_path / "energy_detector_shifts"
    shift_root.mkdir()
    with pytest.raises(ValueError, match="unclaimed shift tables"):
        process_energy_stack(tmp_path, (acquisition,), tmp_path / "output.zarr")
    assert shift_root.is_dir()


def test_stack_append_and_resume_with_synthetic_data(tmp_path: Path) -> None:
    h5_path = tmp_path / "example_stack_data.h5"
    x = np.tile(np.arange(40, dtype=np.float64), (4, 1))
    x[1::2] = x[1::2, ::-1]
    with h5py.File(h5_path, "w") as h5:
        h5["hexapod_waves/x"] = x.ravel()
        h5["hexapod_waves/y"] = np.repeat(np.arange(4), 40)
    acquisitions = tuple(make_acquisition(tmp_path, energy) for energy in (270, 271))
    profile = (200 + 100 * np.sin(np.arange(40) / 5)).astype("<u4")
    counts = np.zeros((4, 40, 256), dtype="<u4")
    counts[:, :, 0] = profile
    counts[1::2] = counts[1::2, ::-1]
    for acquisition in acquisitions:
        counts.tofile(acquisition.detector_files[0])

    output = tmp_path / "output.zarr"
    process_energy_stack(tmp_path, acquisitions[:1], output)
    result = process_energy_stack(tmp_path, acquisitions, output, resume=True)
    assert result["processed_this_run"] == [271]
    with xr.open_zarr(output, consolidated=True, chunks=None) as dataset:
        assert dataset.incident_energy.values.tolist() == [270, 271]
        assert dataset.incident_energy.attrs["source"] == "acquisition directory name"
        assert dataset.attrs["title"] == "Registered CLS SGM incident-energy stack"
        assert dataset.source_fingerprint.shape == (2,)
