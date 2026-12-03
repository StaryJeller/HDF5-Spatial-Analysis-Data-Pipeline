"""Export the stitched overview and fine stack to spatially referenced GeoTIFFs."""

from __future__ import annotations

import argparse
from pathlib import Path

from transform_pipeline.gis_export.geotiff_products import (
    export_fine_stack_geotiff,
    export_overview_geotiff,
    export_overview_spectrum_geotiff,
)


def main() -> None:
    parser = argparse.ArgumentParser(
        description=(
            "Export a stitched count overview, optional channel spectrum, "
            "and fine-stack count cube to local-coordinate GeoTIFFs."
        )
    )
    parser.add_argument("overview_store", type=Path)
    parser.add_argument("fine_stack_store", type=Path)
    parser.add_argument("--overview-output", type=Path, default=None)
    parser.add_argument(
        "--overview-spectrum-store",
        type=Path,
        default=None,
        help=(
            "Optional stitched Zarr store created with --include-spectral "
            "or --include-spectral-stitch."
        ),
    )
    parser.add_argument("--overview-spectrum-output", type=Path, default=None)
    parser.add_argument("--fine-stack-output", type=Path, default=None)
    parser.add_argument(
        "--overview-incident-energy-ev",
        type=float,
        default=None,
        help=(
            "Known incident energy for the overview acquisition; recorded as "
            "operator-provided context, not as detector-channel calibration."
        ),
    )
    parser.add_argument(
        "--overview-id",
        required=True,
        help="Sample identifier used in the overview's local CRS and tags.",
    )
    parser.add_argument(
        "--fine-stack-id",
        required=True,
        help="Sample/ROI identifier used in the fine stack's local CRS and tags.",
    )
    parser.add_argument("--overwrite", action="store_true")
    args = parser.parse_args()

    if args.overview_spectrum_output and not args.overview_spectrum_store:
        parser.error("--overview-spectrum-output requires --overview-spectrum-store.")

    overview_output = args.overview_output or (
        args.overview_store.parent / "mosaic_intensity_georeferenced.tif"
    )
    fine_stack_output = args.fine_stack_output or (
        args.fine_stack_store.parent
        / "sdd3_integrated_counts_by_energy_georeferenced.tif"
    )
    spectrum_output = None
    if args.overview_spectrum_store:
        spectrum_output = args.overview_spectrum_output or (
            args.overview_spectrum_store.parent
            / "mosaic_spectral_channels_georeferenced.tif"
        )
    if not args.overwrite:
        outputs = [overview_output, fine_stack_output]
        if spectrum_output:
            outputs.append(spectrum_output)
        existing = [path for path in outputs if path.exists()]
        if existing:
            raise FileExistsError(
                "Output already exists; choose new output paths or pass --overwrite: "
                + ", ".join(str(path) for path in existing)
            )

    overview = export_overview_geotiff(
        args.overview_store,
        overview_output,
        args.overview_id,
        args.overwrite,
        args.overview_incident_energy_ev,
    )
    spectrum = None
    if args.overview_spectrum_store:
        spectrum = export_overview_spectrum_geotiff(
            args.overview_spectrum_store,
            spectrum_output,
            args.overview_id,
            args.overwrite,
            args.overview_incident_energy_ev,
        )
    fine_stack = export_fine_stack_geotiff(
        args.fine_stack_store,
        fine_stack_output,
        args.fine_stack_id,
        args.overwrite,
    )
    print(f"Overview GeoTIFF: {overview}")
    if spectrum:
        print(f"Overview spectrum GeoTIFF: {spectrum}")
    print(f"Fine-stack GeoTIFF: {fine_stack}")


if __name__ == "__main__":
    main()
