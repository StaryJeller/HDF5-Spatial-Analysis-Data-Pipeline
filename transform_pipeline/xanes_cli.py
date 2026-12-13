from __future__ import annotations

import argparse
from pathlib import Path

from transform_pipeline.transforms.detectors import VALID_COMBINATION_MODES
from transform_pipeline.xanes import (
    discover_energy_acquisitions,
    process_energy_stack,
    select_acquisitions,
)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Convert a CLS SGM incident-energy stack into a registered "
            "hyperspectral Zarr dataset."
        )
    )
    parser.add_argument("stack_root", type=Path)
    parser.add_argument("--output", type=Path, default=None)
    parser.add_argument("--combine", choices=VALID_COMBINATION_MODES, default="sum")
    parser.add_argument("--minimum-energy", type=float, default=None)
    parser.add_argument("--maximum-energy", type=float, default=None)
    parser.add_argument("--max-energies", type=int, default=None)
    parser.add_argument("--overwrite", action="store_true")
    parser.add_argument("--resume", action="store_true")
    return parser


def main() -> None:
    args = build_parser().parse_args()
    if args.overwrite and args.resume:
        raise ValueError("Choose either --overwrite or --resume, not both.")
    stack_root = args.stack_root.resolve()
    output = (
        args.output or stack_root / "processed_output" / "canonical_xanes_stack.zarr"
    )
    acquisitions = discover_energy_acquisitions(stack_root)
    selected = select_acquisitions(
        acquisitions,
        minimum_energy=args.minimum_energy,
        maximum_energy=args.maximum_energy,
        max_energies=args.max_energies,
    )
    manifest = process_energy_stack(
        stack_root,
        selected,
        output,
        combination_mode=args.combine,
        overwrite=args.overwrite,
        resume=args.resume,
    )
    print(f"XANES store: {manifest['output_store']}")
    print(f"Completed energies: {len(manifest['completed_energies'])}")
    print(f"Dimensions: {manifest['dimensions']}")


if __name__ == "__main__":
    main()
