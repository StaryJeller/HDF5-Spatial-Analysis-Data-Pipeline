import csv
from pathlib import Path

import h5py
import pytest

from transform_pipeline.xanes.discovery import EnergyAcquisition
from transform_pipeline.xanes.metadata import (
    build_monitor_table,
    inspect_flyer_csv,
    inventory_hdf5,
    merge_hdf5_monitor_values,
)


def test_hdf5_inventory_records_dataset_metadata(tmp_path: Path) -> None:
    path = tmp_path / "stack_data.h5"
    with h5py.File(path, "w") as handle:
        dataset = handle.create_dataset("entry/energy", data=[270.0, 271.0])
        dataset.attrs["units"] = "eV"
    records = inventory_hdf5(path)
    energy = next(record for record in records if record.path == "/entry/energy")
    assert energy.shape == [2]
    assert energy.dtype == "float64"
    assert energy.attributes["units"] == "eV"


def test_flyer_monitor_candidates_are_summarized(tmp_path: Path) -> None:
    directory = tmp_path / "sample_270_00eV"
    directory.mkdir()
    csv_path = directory / "mcc_flyer_0.csv"
    with csv_path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream)
        writer.writerow(
            ["mono_energy", "I0", "ring_current", "dwell_time", "sample_x", "sample_y"]
        )
        writer.writerow([270.0, 100.0, 250.0, 0.1, 1.0, 2.0])
        writer.writerow([270.0, 102.0, 249.0, 0.1, 1.1, 2.1])
    acquisition = EnergyAcquisition(270.0, 0, directory, csv_path, tuple())
    record = inspect_flyer_csv(acquisition)
    table = build_monitor_table([record])
    assert table[0]["incident_energy_column"] == "mono_energy"
    assert table[0]["incident_energy_median"] == 270.0
    assert table[0]["i0_column"] == "I0"
    assert table[0]["i0_median"] == 101.0
    assert table[0]["dwell_time_median"] == 0.1


def test_hdf5_values_are_merged_without_becoming_i0(tmp_path: Path) -> None:
    hdf5_path = tmp_path / "stack_data.h5"
    with h5py.File(hdf5_path, "w") as handle:
        handle.create_dataset("/map_data/energy", data=[270.0])
        handle.create_dataset("/map_data/ring_current", data=[219.0])
        handle.create_group("/stack_metadata").attrs["time_per_map"] = 5.0

    monitor_rows = [
        {
            "incident_energy_ev_folder": 270.0,
            "acquisition_index": 0,
            "energy_directory": "sample",
            "flyer_csv": "flyer.csv",
            "flyer_row_count": 576,
        }
    ]
    merged = merge_hdf5_monitor_values(monitor_rows, hdf5_path)

    assert merged[0]["reported_energy_ev_hdf5"] == 270.0
    assert merged[0]["energy_axis_difference_ev"] == 0.0
    assert merged[0]["ring_current_hdf5"] == 219.0
    assert merged[0]["ring_current_hdf5_status"] == "stack_level_candidate_not_i0"
    assert merged[0]["dwell_time_s_hdf5"] == 5.0
    assert merged[0]["hdf5_pairing_status"] == (
        "assumed_flyer_index_matches_hdf5_position"
    )


def test_hdf5_values_follow_flyer_index_not_energy_order(tmp_path: Path) -> None:
    hdf5_path = tmp_path / "stack_data.h5"
    with h5py.File(hdf5_path, "w") as handle:
        handle.create_dataset("/map_data/energy", data=[280.0, 270.0])
        handle.create_dataset("/map_data/ring_current", data=[210.0, 220.0])
        handle.create_group("/stack_metadata")
    rows = [
        {"incident_energy_ev_folder": 270.0, "acquisition_index": 1},
        {"incident_energy_ev_folder": 280.0, "acquisition_index": 0},
    ]

    merged = merge_hdf5_monitor_values(rows, hdf5_path)
    assert [row["reported_energy_ev_hdf5"] for row in merged] == [270.0, 280.0]
    assert [row["ring_current_hdf5"] for row in merged] == [220.0, 210.0]


@pytest.mark.parametrize("indexes", [[0, 0], [0, 2], [1, 2]])
def test_hdf5_values_reject_unmapped_flyer_indexes(
    tmp_path: Path, indexes: list[int]
) -> None:
    hdf5_path = tmp_path / "stack_data.h5"
    with h5py.File(hdf5_path, "w") as handle:
        handle.create_dataset("/map_data/energy", data=[270.0, 280.0])
        handle.create_dataset("/map_data/ring_current", data=[220.0, 221.0])
        handle.create_group("/stack_metadata")
    with pytest.raises(ValueError, match="zero-based"):
        merge_hdf5_monitor_values(
            [
                {"incident_energy_ev_folder": energy, "acquisition_index": index}
                for energy, index in zip([270.0, 280.0], indexes, strict=True)
            ],
            hdf5_path,
        )
