"""Local and normalized coordinate systems for sample-centric GIS operations."""

from __future__ import annotations

from dataclasses import dataclass
from typing import NamedTuple

import numpy as np


class AffineTransform(NamedTuple):
    """2D affine transformation [x_out, y_out] = A @ [x_in, y_in, 1]."""

    a11: float
    a12: float
    a21: float
    a22: float
    tx: float
    ty: float

    def apply(self, points: np.ndarray) -> np.ndarray:
        """Apply transformation to Nx2 array of (x, y) coordinates."""
        points = np.atleast_2d(np.asarray(points, dtype=np.float64))
        if points.shape[1] != 2:
            raise ValueError(f"Expected Nx2 points, got {points.shape}")
        x, y = points[:, 0], points[:, 1]
        x_out = self.a11 * x + self.a12 * y + self.tx
        y_out = self.a21 * x + self.a22 * y + self.ty
        return np.column_stack([x_out, y_out])

    def inverse(self) -> AffineTransform:
        """Compute inverse transformation."""
        det = self.a11 * self.a22 - self.a12 * self.a21
        if abs(det) < 1e-15:
            raise ValueError("Affine matrix is singular; inverse does not exist")
        b11 = self.a22 / det
        b12 = -self.a12 / det
        b21 = -self.a21 / det
        b22 = self.a11 / det
        btx = -(b11 * self.tx + b12 * self.ty)
        bty = -(b21 * self.tx + b22 * self.ty)
        return AffineTransform(b11, b12, b21, b22, btx, bty)

    def to_gdal_geotransform(self) -> tuple[float, ...]:
        """Convert to GDAL 6-element geotransform tuple (c_x, pixel_width_x, shear_yx, c_y, shear_xy, pixel_width_y).

        Assumes transformation maps pixel (i, j) in row/column to (x, y) in physical space:
        x = a11*i + a12*j + tx
        y = a21*i + a22*j + ty

        GDAL geotransform assumes (c_x, c_y) is the coordinate of pixel (0, 0) corner.
        """
        return (self.tx, self.a11, self.a12, self.ty, self.a21, self.a22)


@dataclass
class LocalCoordinateSystem:
    """Physical sample-local coordinate system in millimeters.

    Attributes:
        sample_id: Unique sample identifier.
        origin_x_mm: X coordinate of reference origin (typically sample center).
        origin_y_mm: Y coordinate of reference origin.
        units: Length units (default "mm").
        notes: Optional metadata (e.g., "origin=sample_center", "from_ct_scan").
    """

    sample_id: str
    origin_x_mm: float
    origin_y_mm: float
    units: str = "mm"
    notes: str = ""

    def translate_coordinates(
        self, points: np.ndarray, offset_x_mm: float, offset_y_mm: float
    ) -> np.ndarray:
        """Translate points relative to this system's origin.

        Args:
            points: Nx2 array of (x, y) in sample-local coordinates.
            offset_x_mm: X translation.
            offset_y_mm: Y translation.

        Returns:
            Translated Nx2 array.
        """
        points = np.atleast_2d(np.asarray(points, dtype=np.float64))
        return points + np.array([offset_x_mm, offset_y_mm])

    def distance_from_origin(self, points: np.ndarray) -> np.ndarray:
        """Compute Euclidean distance from origin to each point."""
        points = np.atleast_2d(np.asarray(points, dtype=np.float64))
        dx = points[:, 0] - self.origin_x_mm
        dy = points[:, 1] - self.origin_y_mm
        return np.sqrt(dx**2 + dy**2)


@dataclass
class NormalizedSampleGeometry:
    """Dimensionless normalized sample coordinates for cross-sample comparison.

    Maps sample-local (x_mm, y_mm) to normalized (u, v) ∈ [-1, 1] using
    sample center and either isotropic radius or separate dimensions.

    Attributes:
        sample_id: Unique sample identifier.
        center_x_mm: Sample center X in millimeters.
        center_y_mm: Sample center Y in millimeters.
        radius_or_width_mm: For circular: radius; for elliptical: half-width along u axis.
        height_or_width_mm: For elliptical samples only; half-height along v axis.
        orientation_deg: Optional rotation angle in degrees (0=no rotation).
        geometry_type: "circular" or "elliptical".
    """

    sample_id: str
    center_x_mm: float
    center_y_mm: float
    radius_or_width_mm: float
    height_or_width_mm: float | None = None
    orientation_deg: float = 0.0
    geometry_type: str = "circular"

    def __post_init__(self) -> None:
        if self.geometry_type not in ("circular", "elliptical"):
            raise ValueError(
                f"geometry_type must be 'circular' or 'elliptical', not {self.geometry_type}"
            )
        if self.geometry_type == "elliptical" and self.height_or_width_mm is None:
            raise ValueError("height_or_width_mm required for elliptical geometry")

    def sample_to_normalized(self, points: np.ndarray) -> np.ndarray:
        """Convert sample-local (x_mm, y_mm) to normalized (u, v).

        Args:
            points: Nx2 array of (x_mm, y_mm).

        Returns:
            Nx2 array of (u, v) where u, v ∈ [-1, 1] ideally.
        """
        points = np.atleast_2d(np.asarray(points, dtype=np.float64))

        dx = points[:, 0] - self.center_x_mm
        dy = points[:, 1] - self.center_y_mm

        # Rotate by -orientation to align sample axes
        if self.orientation_deg != 0.0:
            theta = -np.radians(self.orientation_deg)
            cos_t = np.cos(theta)
            sin_t = np.sin(theta)
            dx_rot = cos_t * dx - sin_t * dy
            dy_rot = sin_t * dx + cos_t * dy
            dx, dy = dx_rot, dy_rot

        # Normalize by sample dimensions
        if self.geometry_type == "circular":
            u = dx / self.radius_or_width_mm
            v = dy / self.radius_or_width_mm
        else:  # elliptical
            u = dx / self.radius_or_width_mm
            v = dy / self.height_or_width_mm

        return np.column_stack([u, v])

    def normalized_to_sample(self, points: np.ndarray) -> np.ndarray:
        """Convert normalized (u, v) back to sample-local (x_mm, y_mm).

        Args:
            points: Nx2 array of (u, v).

        Returns:
            Nx2 array of (x_mm, y_mm).
        """
        points = np.atleast_2d(np.asarray(points, dtype=np.float64))

        # Denormalize
        if self.geometry_type == "circular":
            dx = points[:, 0] * self.radius_or_width_mm
            dy = points[:, 1] * self.radius_or_width_mm
        else:  # elliptical
            dx = points[:, 0] * self.radius_or_width_mm
            dy = points[:, 1] * self.height_or_width_mm

        # Rotate by +orientation to restore original frame
        if self.orientation_deg != 0.0:
            theta = np.radians(self.orientation_deg)
            cos_t = np.cos(theta)
            sin_t = np.sin(theta)
            dx = cos_t * dx - sin_t * dy
            dy = sin_t * dx + cos_t * dy

        x = dx + self.center_x_mm
        y = dy + self.center_y_mm

        return np.column_stack([x, y])

    def distance_to_edge_mm(self, points: np.ndarray) -> np.ndarray:
        """Compute distance from each point to sample edge.

        For circular: edge_distance = radius - distance_from_center.
        For elliptical: uses ellipse distance formula.

        Args:
            points: Nx2 array of (x_mm, y_mm) in sample-local coordinates.

        Returns:
            1D array of distances to edge (positive inside, negative outside).
        """
        points = np.atleast_2d(np.asarray(points, dtype=np.float64))
        u, v = self.sample_to_normalized(points).T

        if self.geometry_type == "circular":
            r_norm = np.sqrt(u**2 + v**2)
            edge_dist_norm = 1.0 - r_norm
            edge_dist_mm = edge_dist_norm * self.radius_or_width_mm
        else:  # elliptical
            # Ellipse: (u/a)^2 + (v/b)^2 = 1
            # Distance to edge approximated via ellipse distance metric
            r_ellipse = np.sqrt((u**2) + (v**2))  # Simple Euclidean; more complex for exact ellipse
            edge_dist_norm = 1.0 - r_ellipse
            edge_dist_mm = edge_dist_norm * self.radius_or_width_mm

        return edge_dist_mm


@dataclass
class ROILinkageManifest:
    """Metadata linking a targeted fine-stack ROI to its parent overview.

    Attributes:
        roi_id: Unique ROI identifier.
        sample_id: Parent sample.
        parent_quadrant: Quadrant ID (e.g., "SE", "NW") or None for whole overview.
        stack_id: HDF5 or Zarr stack identifier.
        stack_path: Filesystem path to stack product.
        x_min_mm: ROI bounding box in sample-local coordinates.
        x_max_mm: ROI bounding box in sample-local coordinates.
        y_min_mm: ROI bounding box in sample-local coordinates.
        y_max_mm: ROI bounding box in sample-local coordinates.
        energy_min_ev: Spectral range (if multi-energy).
        energy_max_ev: Spectral range (if multi-energy).
        energy_count: Number of incident energies in stack.
        roi_selection_basis: Reproducible criteria used to select this ROI.
        prospective: If True, ROI was selected before spectral acquisition;
                     if False, selected after viewing results.
        acquisition_datetime: ISO 8601 timestamp of stack acquisition.
        notes: Optional additional metadata.
    """

    roi_id: str
    sample_id: str
    parent_quadrant: str | None
    stack_id: str
    stack_path: str
    x_min_mm: float
    x_max_mm: float
    y_min_mm: float
    y_max_mm: float
    energy_min_ev: float
    energy_max_ev: float
    energy_count: int
    roi_selection_basis: str
    prospective: bool
    acquisition_datetime: str
    notes: str = ""

    def bounds_in_normalized_coords(
        self, normalized_geometry: NormalizedSampleGeometry
    ) -> dict[str, float]:
        """Project ROI bounds into normalized sample coordinates."""
        corners = np.array(
            [
                [self.x_min_mm, self.y_min_mm],
                [self.x_max_mm, self.y_min_mm],
                [self.x_max_mm, self.y_max_mm],
                [self.x_min_mm, self.y_max_mm],
            ]
        )
        u_v = normalized_geometry.sample_to_normalized(corners)
        return {
            "u_min": u_v[:, 0].min(),
            "u_max": u_v[:, 0].max(),
            "v_min": u_v[:, 1].min(),
            "v_max": u_v[:, 1].max(),
        }

    def to_dict(self) -> dict:
        """Serialize to dictionary for storage in CSV or JSON."""
        return {
            "roi_id": self.roi_id,
            "sample_id": self.sample_id,
            "parent_quadrant": self.parent_quadrant or "whole_overview",
            "stack_id": self.stack_id,
            "stack_path": str(self.stack_path),
            "x_min_mm": self.x_min_mm,
            "x_max_mm": self.x_max_mm,
            "y_min_mm": self.y_min_mm,
            "y_max_mm": self.y_max_mm,
            "energy_min_ev": self.energy_min_ev,
            "energy_max_ev": self.energy_max_ev,
            "energy_count": self.energy_count,
            "roi_selection_basis": self.roi_selection_basis,
            "prospective": self.prospective,
            "acquisition_datetime": self.acquisition_datetime,
            "notes": self.notes,
        }

    @classmethod
    def from_dict(cls, data: dict) -> ROILinkageManifest:
        """Reconstruct from dictionary."""
        data = dict(data)
        if data.get("parent_quadrant") == "whole_overview":
            data["parent_quadrant"] = None
        return cls(**data)
