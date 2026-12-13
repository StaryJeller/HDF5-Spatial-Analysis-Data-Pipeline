"""Manifest and schema for linking targeted fine-stack ROIs to overview locations."""

from __future__ import annotations

import csv
from collections.abc import Sequence
from pathlib import Path

from .coordinates import ROILinkageManifest


class ROILinkageManifestManager:
    """Manage ROI linkage manifests (CSV records of ROI-to-overview relationships)."""

    @staticmethod
    def write_manifest_csv(
        path: Path,
        manifests: Sequence[ROILinkageManifest],
        overwrite: bool = False,
    ) -> None:
        """Write ROI linkage manifests to CSV.

        Args:
            path: Output CSV file path.
            manifests: Sequence of ROILinkageManifest objects.
            overwrite: If False, raise error if file exists.
        """
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)

        if path.exists() and not overwrite:
            raise FileExistsError(
                f"{path} already exists; use overwrite=True to replace"
            )

        if not manifests:
            raise ValueError("No manifests to write")

        # Field order: identifiers, coordinates, spectral range, metadata
        fieldnames = [
            "roi_id",
            "sample_id",
            "parent_quadrant",
            "stack_id",
            "stack_path",
            "x_min_mm",
            "x_max_mm",
            "y_min_mm",
            "y_max_mm",
            "energy_min_ev",
            "energy_max_ev",
            "energy_count",
            "roi_selection_basis",
            "prospective",
            "acquisition_datetime",
            "notes",
        ]

        with open(path, "w", newline="") as csvfile:
            writer = csv.DictWriter(csvfile, fieldnames=fieldnames)
            writer.writeheader()
            for manifest in manifests:
                writer.writerow(manifest.to_dict())

        print(f"Wrote ROI linkage manifest CSV: {path}")
        print(f"  {len(manifests)} ROIs recorded")

    @staticmethod
    def read_manifest_csv(path: Path) -> list[ROILinkageManifest]:
        """Read ROI linkage manifests from CSV.

        Args:
            path: Input CSV file path.

        Returns:
            List of ROILinkageManifest objects.
        """
        path = Path(path)

        manifests = []
        with open(path) as csvfile:
            reader = csv.DictReader(csvfile)
            for row in reader:
                # Convert numeric fields
                row["x_min_mm"] = float(row["x_min_mm"])
                row["x_max_mm"] = float(row["x_max_mm"])
                row["y_min_mm"] = float(row["y_min_mm"])
                row["y_max_mm"] = float(row["y_max_mm"])
                row["energy_min_ev"] = float(row["energy_min_ev"])
                row["energy_max_ev"] = float(row["energy_max_ev"])
                row["energy_count"] = int(row["energy_count"])
                row["prospective"] = row["prospective"].lower() in ("true", "yes", "1")

                manifests.append(ROILinkageManifest.from_dict(row))

        return manifests

    @staticmethod
    def group_by_sample(
        manifests: Sequence[ROILinkageManifest],
    ) -> dict[str, list[ROILinkageManifest]]:
        """Group manifests by sample ID.

        Args:
            manifests: Sequence of ROILinkageManifest objects.

        Returns:
            Mapping sample_id -> list of ROILinkageManifest objects.
        """
        grouped = {}
        for manifest in manifests:
            if manifest.sample_id not in grouped:
                grouped[manifest.sample_id] = []
            grouped[manifest.sample_id].append(manifest)
        return grouped

    @staticmethod
    def group_by_quadrant(
        manifests: Sequence[ROILinkageManifest],
    ) -> dict[str, list[ROILinkageManifest]]:
        """Group manifests by quadrant (sample_id + parent_quadrant).

        Args:
            manifests: Sequence of ROILinkageManifest objects.

        Returns:
            Mapping (sample_id, quadrant) -> list of ROILinkageManifest objects.
        """
        grouped = {}
        for manifest in manifests:
            key = (manifest.sample_id, manifest.parent_quadrant or "whole")
            if key not in grouped:
                grouped[key] = []
            grouped[key].append(manifest)
        return grouped

    @staticmethod
    def validate_uniqueness(
        manifests: Sequence[ROILinkageManifest],
    ) -> tuple[bool, str]:
        """Validate that ROI IDs are unique.

        Args:
            manifests: Sequence of ROILinkageManifest objects.

        Returns:
            (is_valid, message) tuple.
        """
        roi_ids = [m.roi_id for m in manifests]
        if len(roi_ids) != len(set(roi_ids)):
            duplicates = [rid for rid in set(roi_ids) if roi_ids.count(rid) > 1]
            return False, f"Duplicate ROI IDs: {duplicates}"
        return True, "All ROI IDs unique"

    @staticmethod
    def validate_coverage(
        manifests: Sequence[ROILinkageManifest],
    ) -> dict[str, dict[str, int]]:
        """Generate coverage report: ROI count by sample and quadrant.

        Args:
            manifests: Sequence of ROILinkageManifest objects.

        Returns:
            Nested dict: sample_id -> quadrant -> roi_count.
        """
        coverage = {}
        for manifest in manifests:
            if manifest.sample_id not in coverage:
                coverage[manifest.sample_id] = {}
            quadrant = manifest.parent_quadrant or "whole"
            if quadrant not in coverage[manifest.sample_id]:
                coverage[manifest.sample_id][quadrant] = 0
            coverage[manifest.sample_id][quadrant] += 1
        return coverage
