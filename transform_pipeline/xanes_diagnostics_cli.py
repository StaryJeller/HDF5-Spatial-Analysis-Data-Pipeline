from __future__ import annotations

import argparse
from pathlib import Path

from transform_pipeline.xanes.diagnostics import run_xanes_diagnostics


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Create registration and spectral previews from a processed "
            "incident-energy XANES Zarr stack."
        )
    )
    parser.add_argument("source_store", type=Path)
    parser.add_argument("--shift-directory", type=Path, default=None)
    parser.add_argument("--output-directory", type=Path, default=None)
    return parser


def main() -> None:
    args = build_parser().parse_args()
    result = run_xanes_diagnostics(
        args.source_store,
        shift_root=args.shift_directory,
        output_directory=args.output_directory,
    )
    print(f"Registration records: {result['quality_record_count']}")
    print(f"Records with warnings: {result['warning_record_count']}")
    print(f"Preview: {result['outputs']['registered_energy_contact_sheet']}")
    print(f"Spectral plot: {result['outputs']['aggregate_detector_spectra_png']}")
    print(f"Outputs: {Path(result['outputs']['registration_quality_csv']).parent}")


if __name__ == "__main__":
    main()
