from __future__ import annotations

import argparse
from pathlib import Path

from transform_pipeline.xanes.normalization import derive_normalized_xanes


def main() -> None:
    parser = argparse.ArgumentParser(
        description=(
            "Apply the selected baseline normalization to an SDD3 "
            "primary-peak XANES store."
        )
    )
    parser.add_argument("source_store", type=Path)
    parser.add_argument("--output-store", type=Path, default=None)
    parser.add_argument("--overwrite", action="store_true")
    args = parser.parse_args()

    result = derive_normalized_xanes(
        args.source_store,
        args.output_store,
        args.overwrite,
    )
    print(f"Output store: {result['output_store']}")
    print(f"Windows: {result['pre_edge_window']} and {result['post_edge_window']}")
    print(f"Quality pixels: {result['quality_pixel_fraction']:.6f}")
    print(f"Dimensions: {result['dimensions']}")


if __name__ == "__main__":
    main()
