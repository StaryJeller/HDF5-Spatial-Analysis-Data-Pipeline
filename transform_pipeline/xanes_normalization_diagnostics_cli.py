from __future__ import annotations

import argparse
from pathlib import Path

from transform_pipeline.xanes.normalization_diagnostics import (
    run_normalization_window_diagnostics,
)


def main() -> None:
    parser = argparse.ArgumentParser(
        description=(
            "Compare XANES pre-edge and post-edge baseline windows "
            "without selecting a final normalization."
        )
    )
    parser.add_argument("source_store", type=Path)
    parser.add_argument("--output-directory", type=Path, default=None)
    args = parser.parse_args()
    result = run_normalization_window_diagnostics(
        args.source_store, args.output_directory
    )
    print(f"Candidates evaluated: {result['candidate_count']}")
    for item in result["candidates"]:
        print(
            f"{item['candidate']}: "
            f"positive jump={item['positive_edge_jump_fraction']:.6f}, "
            f"quality={item['quality_pixel_fraction']:.6f}, "
            f"pre RMS={item['median_pre_fit_rms']}, "
            f"post RMS={item['median_post_fit_rms']}"
        )
    print(f"Outputs: {Path(result['outputs']['metrics_csv']).parent}")


if __name__ == "__main__":
    main()
