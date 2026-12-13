from __future__ import annotations

import csv
import json
import re
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import h5py
import numpy as np

from transform_pipeline.xanes.discovery import (
    EnergyAcquisition,
    discover_energy_acquisitions,
    discover_stack_hdf5,
)

MONITOR_PATTERNS = {
    "incident_energy": re.compile(
        r"(^|[^a-z])(energy|ev|mono|monochromator)([^a-z]|$)", re.I
    ),
    "i0": re.compile(
        r"(^|[^a-z])(i0|i_0|incident.?flux|upstream|photodiode)([^a-z]|$)", re.I
    ),
    "ring_current": re.compile(
        r"(^|[^a-z])(ring.?current|beam.?current)([^a-z]|$)", re.I
    ),
    "dwell_time": re.compile(
        r"(^|[^a-z])(dwell|integration.?time|count.?time|exposure)([^a-z]|$)", re.I
    ),
    "timestamp": re.compile(r"(^|[^a-z])(time|timestamp|date)([^a-z]|$)", re.I),
    "transmission": re.compile(
        r"(^|[^a-z])(it|i1|transmission|downstream)([^a-z]|$)", re.I
    ),
    "x": re.compile(r"(^|[^a-z])(x|sample.?x|motor.?x)([^a-z]|$)", re.I),
    "y": re.compile(r"(^|[^a-z])(y|sample.?y|motor.?y)([^a-z]|$)", re.I),
}


@dataclass(frozen=True)
class Hdf5Record:
    path: str
    kind: str
    shape: list[int] | None
    dtype: str | None
    attributes: dict[str, Any]


def _json_value(value: Any) -> Any:
    if isinstance(value, bytes):
        return value.decode("utf-8", errors="replace")
    if isinstance(value, np.ndarray):
        if value.size <= 32:
            return [_json_value(item) for item in value.tolist()]
        return {
            "shape": list(value.shape),
            "dtype": str(value.dtype),
            "preview": [_json_value(item) for item in value.flat[:8]],
        }
    if isinstance(value, np.generic):
        return _json_value(value.item())
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    return str(value)


def _attributes(obj) -> dict[str, Any]:
    return {str(key): _json_value(value) for key, value in obj.attrs.items()}


def inventory_hdf5(path: Path) -> list[Hdf5Record]:
    records: list[Hdf5Record] = []
    with h5py.File(path, "r") as handle:
        records.append(Hdf5Record("/", "group", None, None, _attributes(handle)))

        def visit(name: str, obj) -> None:
            object_path = "/" + name
            if isinstance(obj, h5py.Dataset):
                records.append(
                    Hdf5Record(
                        object_path,
                        "dataset",
                        list(obj.shape),
                        str(obj.dtype),
                        _attributes(obj),
                    )
                )
            elif isinstance(obj, h5py.Group):
                records.append(
                    Hdf5Record(object_path, "group", None, None, _attributes(obj))
                )

        handle.visititems(visit)
    return records


def _matches(name: str) -> list[str]:
    normalized = name.replace(".", "_").replace("-", "_")
    return [
        label
        for label, pattern in MONITOR_PATTERNS.items()
        if pattern.search(normalized)
    ]


def _parse_numeric(value: str) -> float | None:
    text = value.strip()
    if text == "":
        return None
    try:
        number = float(text)
    except ValueError:
        return None
    return number if np.isfinite(number) else None


def inspect_flyer_csv(acquisition: EnergyAcquisition) -> dict:
    path = acquisition.csv_file
    with path.open("r", newline="", encoding="utf-8-sig", errors="replace") as stream:
        reader = csv.DictReader(stream)
        fieldnames = list(reader.fieldnames or [])
        rows = list(reader)
    columns = []
    for name in fieldnames:
        raw_values = [row.get(name, "") for row in rows]
        numeric_values = [
            value
            for value in (_parse_numeric(item) for item in raw_values)
            if value is not None
        ]
        record = {
            "name": name,
            "candidate_roles": _matches(name),
            "row_count": len(rows),
            "nonempty_count": sum(item.strip() != "" for item in raw_values),
            "numeric_count": len(numeric_values),
            "sample_values": raw_values[:5],
        }
        if numeric_values:
            values = np.asarray(numeric_values, dtype=np.float64)
            record["numeric_summary"] = {
                "minimum": float(values.min()),
                "maximum": float(values.max()),
                "mean": float(values.mean()),
                "median": float(np.median(values)),
                "standard_deviation": float(values.std()),
            }
        columns.append(record)
    return {
        "incident_energy_ev_folder": acquisition.incident_energy_ev,
        "acquisition_index": acquisition.acquisition_index,
        "energy_directory": acquisition.directory.name,
        "csv_path": str(path),
        "row_count": len(rows),
        "columns": columns,
    }


def _candidate_value(
    csv_record: dict, role: str
) -> tuple[str | None, float | None, str]:
    matches = [
        column
        for column in csv_record["columns"]
        if role in column["candidate_roles"] and column.get("numeric_count", 0) > 0
    ]
    if len(matches) == 1:
        column = matches[0]
        return column["name"], column["numeric_summary"]["median"], "single_candidate"
    if len(matches) > 1:
        return None, None, "multiple_candidates"
    return None, None, "not_found"


def build_monitor_table(csv_records: list[dict]) -> list[dict]:
    output = []
    for record in csv_records:
        row = {
            "incident_energy_ev_folder": record["incident_energy_ev_folder"],
            "acquisition_index": record["acquisition_index"],
            "energy_directory": record["energy_directory"],
            "flyer_csv": record["csv_path"],
            "flyer_row_count": record["row_count"],
        }
        for role in (
            "incident_energy",
            "i0",
            "ring_current",
            "dwell_time",
            "timestamp",
            "transmission",
        ):
            column, value, status = _candidate_value(record, role)
            row[f"{role}_column"] = column or ""
            row[f"{role}_median"] = "" if value is None else value
            row[f"{role}_status"] = status
        output.append(row)
    return output


def merge_hdf5_monitor_values(
    monitor_rows: list[dict],
    hdf5_path: Path,
) -> list[dict]:
    """Pair HDF5 arrays with zero-based flyer indexes, not energy-sorted rows.

    This assumes the flyer index identifies the corresponding HDF5 array
    position. Confirm that relationship for each acquisition.
    """
    with h5py.File(hdf5_path, "r") as handle:
        reported_energy = np.asarray(handle["/map_data/energy"], dtype=np.float64)
        ring_current = np.asarray(
            handle["/map_data/ring_current"],
            dtype=np.float64,
        )
        dwell_time = handle.attrs.get(
            "time_per_map",
            handle["/stack_metadata"].attrs.get("time_per_map", None),
        )

    if reported_energy.size != len(monitor_rows):
        raise ValueError(
            "HDF5 reported-energy count does not match flyer acquisition count."
        )
    if ring_current.size != len(monitor_rows):
        raise ValueError(
            "HDF5 ring-current count does not match flyer acquisition count."
        )
    indexes = [row["acquisition_index"] for row in monitor_rows]
    if sorted(indexes) != list(range(len(monitor_rows))):
        raise ValueError(
            "Flyer acquisition indexes must uniquely cover the zero-based HDF5 "
            "array positions."
        )

    output = []
    for row in monitor_rows:
        position = row["acquisition_index"]
        merged = dict(row)
        merged["hdf5_pairing_status"] = "assumed_flyer_index_matches_hdf5_position"
        merged["reported_energy_ev_hdf5"] = float(reported_energy[position])
        merged["energy_axis_difference_ev"] = float(reported_energy[position]) - float(
            row["incident_energy_ev_folder"]
        )
        merged["ring_current_hdf5"] = float(ring_current[position])
        merged["ring_current_hdf5_status"] = (
            "stack_level_candidate_not_i0"
            if np.isfinite(ring_current[position])
            else "invalid"
        )
        merged["dwell_time_s_hdf5"] = None if dwell_time is None else float(dwell_time)
        merged["timestamp_status"] = "not_found"
        output.append(merged)
    return output


def run_acquisition_metadata_inventory(
    stack_root: Path, output_directory: Path | None = None
) -> dict:
    stack_root = Path(stack_root).resolve()
    output_directory = Path(
        output_directory or stack_root / "processed_output" / "acquisition_metadata"
    )
    output_directory.mkdir(parents=True, exist_ok=True)
    hdf5_path = discover_stack_hdf5(stack_root)
    acquisitions = discover_energy_acquisitions(stack_root)

    hdf5_records = inventory_hdf5(hdf5_path)
    hdf5_payload = {
        "file": str(hdf5_path),
        "records": [asdict(record) for record in hdf5_records],
        "candidate_paths": {
            role: [
                record.path for record in hdf5_records if role in _matches(record.path)
            ]
            for role in MONITOR_PATTERNS
        },
    }
    hdf5_inventory_path = output_directory / "hdf5_inventory.json"
    hdf5_inventory_path.write_text(
        json.dumps(hdf5_payload, indent=2) + "\n", encoding="utf-8"
    )

    csv_records = [inspect_flyer_csv(item) for item in acquisitions]
    flyer_inventory_path = output_directory / "flyer_column_inventory.json"
    flyer_inventory_path.write_text(
        json.dumps(csv_records, indent=2) + "\n", encoding="utf-8"
    )

    monitor_rows = build_monitor_table(csv_records)
    monitor_rows = merge_hdf5_monitor_values(monitor_rows, hdf5_path)
    monitor_path = output_directory / "acquisition_monitor_table.csv"
    with monitor_path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(monitor_rows[0]))
        writer.writeheader()
        writer.writerows(monitor_rows)

    schema_signatures: dict[tuple[str, ...], list[float]] = {}
    for record in csv_records:
        signature = tuple(column["name"] for column in record["columns"])
        schema_signatures.setdefault(signature, []).append(
            record["incident_energy_ev_folder"]
        )

    summary = {
        "stack_root": str(stack_root),
        "stack_hdf5": str(hdf5_path),
        "energy_acquisition_count": len(acquisitions),
        "energy_min_ev": min(item.incident_energy_ev for item in acquisitions),
        "energy_max_ev": max(item.incident_energy_ev for item in acquisitions),
        "unique_flyer_schema_count": len(schema_signatures),
        "flyer_schemas": [
            {
                "columns": list(columns),
                "energy_count": len(energies),
                "first_energy_ev": min(energies),
                "last_energy_ev": max(energies),
            }
            for columns, energies in schema_signatures.items()
        ],
        "candidate_status_counts": {
            role: {
                status: sum(row[f"{role}_status"] == status for row in monitor_rows)
                for status in ("single_candidate", "multiple_candidates", "not_found")
            }
            for role in (
                "incident_energy",
                "i0",
                "ring_current",
                "dwell_time",
                "timestamp",
                "transmission",
            )
        },
        "transformation_policy": (
            "read-only inventory; no scientific values transformed"
        ),
        "outputs": {
            "hdf5_inventory": str(hdf5_inventory_path),
            "flyer_column_inventory": str(flyer_inventory_path),
            "acquisition_monitor_table": str(monitor_path),
        },
    }
    summary_path = output_directory / "acquisition_metadata_summary.json"
    summary_path.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    return summary
