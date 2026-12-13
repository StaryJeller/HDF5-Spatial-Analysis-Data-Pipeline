from __future__ import annotations

import argparse
from pathlib import Path

from transform_pipeline.xanes.metadata import run_acquisition_metadata_inventory


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Inventory XANES stack HDF5 and flyer monitor metadata "
            "without transforming scientific values."
        )
    )
    parser.add_argument("stack_root", type=Path)
    parser.add_argument("--output-directory", type=Path, default=None)
    return parser


def main() -> None:
    args = build_parser().parse_args()
    summary = run_acquisition_metadata_inventory(args.stack_root, args.output_directory)
    print(f"Energy acquisitions: {summary['energy_acquisition_count']}")
    print(
        f"Energy range: {summary['energy_min_ev']:.2f} "
        f"to {summary['energy_max_ev']:.2f} eV"
    )
    print(f"Flyer schemas: {summary['unique_flyer_schema_count']}")
    for role, counts in summary["candidate_status_counts"].items():
        print(f"{role}: {counts}")
    print(f"Outputs: {Path(summary['outputs']['acquisition_monitor_table']).parent}")


if __name__ == "__main__":
    main()
