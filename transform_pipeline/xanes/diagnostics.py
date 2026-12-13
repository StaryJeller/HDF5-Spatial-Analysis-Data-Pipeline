from __future__ import annotations

import csv
import json
from pathlib import Path

import numpy as np
import xarray as xr
from PIL import Image, ImageDraw

BOUNDARY_THRESHOLD = 1.95
WEAK_GAIN_THRESHOLD = 0.0


def _read_shift_table(path: Path) -> list[dict[str, float]]:
    """Read current or legacy shift-writer column names into one schema."""
    aliases = {
        "row": ("row",),
        "raw_shift": ("raw_shift", "raw_fractional_shift"),
        "smoothed_shift": ("smoothed_shift", "smoothed_fractional_shift"),
        "peak_correlation": ("peak_correlation",),
        "zero_correlation": ("zero_correlation", "zero_shift_correlation"),
        "correlation_gain": ("correlation_gain",),
    }
    rows = []
    with path.open("r", newline="", encoding="utf-8-sig") as stream:
        reader = csv.DictReader(stream)
        available = set(reader.fieldnames or ())
        resolved = {}
        for canonical, candidates in aliases.items():
            selected = next((name for name in candidates if name in available), None)
            if selected is None:
                raise ValueError(
                    f"Shift table missing {canonical!r} in {path}; "
                    f"available columns: {reader.fieldnames}"
                )
            resolved[canonical] = selected
        for record in reader:
            rows.append(
                {
                    canonical: float(record[source])
                    for canonical, source in resolved.items()
                }
            )
    if not rows:
        raise ValueError(f"Shift table is empty: {path}")
    return rows


def _energy_directory_name(energy: float) -> str:
    return f"{energy:07.2f}eV"


def collect_registration_quality(
    dataset: xr.Dataset,
    shift_root: Path,
) -> list[dict]:
    records = []
    detector_ids = [str(value) for value in dataset.detector.values]
    energies = [float(value) for value in dataset.incident_energy.values]

    for energy_index, energy in enumerate(energies):
        energy_dir = Path(shift_root) / _energy_directory_name(energy)
        for detector_index, detector_id in enumerate(detector_ids):
            table_path = energy_dir / f"{detector_id}_subpixel_shifts.csv"
            rows = _read_shift_table(table_path)
            raw = np.asarray([row["raw_shift"] for row in rows], dtype=np.float64)
            smooth = np.asarray(
                [row["smoothed_shift"] for row in rows], dtype=np.float64
            )
            peak = np.asarray(
                [row["peak_correlation"] for row in rows], dtype=np.float64
            )
            gain = np.asarray(
                [row["correlation_gain"] for row in rows], dtype=np.float64
            )
            finite = (
                np.isfinite(raw)
                & np.isfinite(smooth)
                & np.isfinite(peak)
                & np.isfinite(gain)
            )
            validity = np.asarray(
                dataset.detector_validity_mask.isel(
                    incident_energy=energy_index,
                    detector=detector_index,
                ).values,
                dtype=bool,
            )
            boundary_hits = int(
                np.count_nonzero(np.abs(smooth[finite]) >= BOUNDARY_THRESHOLD)
            )
            weak_gains = int(np.count_nonzero(gain[finite] <= WEAK_GAIN_THRESHOLD))
            warnings = []
            if boundary_hits:
                warnings.append("boundary_shift")
            if weak_gains:
                warnings.append("nonpositive_gain")
            if int(np.count_nonzero(~finite)):
                warnings.append("nonfinite_metric")
            records.append(
                {
                    "incident_energy_ev": energy,
                    "detector": detector_id,
                    "odd_row_count": len(rows),
                    "median_raw_shift": float(np.nanmedian(raw)),
                    "median_smoothed_shift": float(np.nanmedian(smooth)),
                    "maximum_absolute_smoothed_shift": float(np.nanmax(np.abs(smooth))),
                    "median_peak_correlation": float(np.nanmedian(peak)),
                    "median_correlation_gain": float(np.nanmedian(gain)),
                    "minimum_correlation_gain": float(np.nanmin(gain)),
                    "boundary_hit_count": boundary_hits,
                    "nonpositive_gain_count": weak_gains,
                    "nonfinite_count": int(np.count_nonzero(~finite)),
                    "valid_pixel_fraction": float(np.mean(validity)),
                    "warning_flags": ";".join(warnings),
                    "shift_csv": str(table_path),
                }
            )
    return records


def aggregate_detector_spectra(dataset: xr.Dataset) -> tuple[np.ndarray, np.ndarray]:
    counts = dataset.detector_counts_registered
    mask = dataset.detector_validity_mask
    finite_counts = counts.where(mask)
    summed = finite_counts.sum(
        dim=("incident_energy", "y", "x"),
        skipna=True,
    ).values
    channels = np.asarray(dataset.detector_channel.values, dtype=np.int32)
    return channels, np.asarray(summed, dtype=np.float64)


def _scale_uint8(image: np.ndarray, mask: np.ndarray) -> np.ndarray:
    values = image[mask & np.isfinite(image)]
    if values.size == 0:
        return np.zeros(image.shape, dtype=np.uint8)
    low, high = np.percentile(values, [1.0, 99.0])
    if high <= low:
        high = low + 1.0
    scaled = np.clip((image - low) / (high - low), 0.0, 1.0)
    output = np.rint(np.nan_to_num(scaled) * 255).astype(np.uint8)
    output[~mask] = 0
    return output


def write_energy_contact_sheet(
    dataset: xr.Dataset,
    path: Path,
    scale_factor: int = 10,
) -> Path:
    """Write up to five registered energy maps, enlarged without smoothing."""
    if not isinstance(scale_factor, int) or scale_factor < 1:
        raise ValueError("scale_factor must be a positive integer.")

    energies = np.asarray(dataset.incident_energy.values, dtype=np.float64)
    indexes = np.unique(
        np.linspace(0, energies.size - 1, min(5, energies.size), dtype=int)
    )
    images = []
    labels = []
    for index in indexes:
        image = np.asarray(
            dataset.combined_total_counts_registered.isel(incident_energy=index).values
        )
        mask = np.asarray(
            dataset.combined_validity_mask.isel(incident_energy=index).values,
            dtype=bool,
        )
        images.append(_scale_uint8(image, mask))
        labels.append(f"{energies[index]:.2f} eV")

    label_height = 22
    gap = 4
    rows, columns = images[0].shape
    panel_width = columns * scale_factor
    panel_height = rows * scale_factor
    canvas = Image.new(
        "L",
        (
            len(images) * panel_width + (len(images) - 1) * gap,
            panel_height + label_height,
        ),
        color=255,
    )
    draw = ImageDraw.Draw(canvas)
    for panel_index, (image, label) in enumerate(zip(images, labels, strict=False)):
        x_offset = panel_index * (panel_width + gap)
        enlarged = Image.fromarray(image, mode="L").resize(
            (panel_width, panel_height),
            resample=Image.Resampling.NEAREST,
        )
        canvas.paste(enlarged, (x_offset, label_height))
        draw.text((x_offset + 2, 5), label, fill=0)
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(path)
    return path


def write_spectral_plot(
    channels: np.ndarray,
    spectra: np.ndarray,
    detector_ids: list[str],
    path: Path,
) -> Path:
    width, height = 1000, 600
    margin_left, margin_right, margin_top, margin_bottom = 75, 35, 40, 65
    canvas = Image.new("RGB", (width, height), color="white")
    draw = ImageDraw.Draw(canvas)
    colors = [(31, 119, 180), (214, 39, 40), (44, 160, 44), (148, 103, 189)]
    positive = spectra[np.isfinite(spectra) & (spectra > 0)]
    maximum = float(positive.max()) if positive.size else 1.0
    x_min, x_max = float(channels.min()), float(channels.max())
    plot_width = width - margin_left - margin_right
    plot_height = height - margin_top - margin_bottom
    draw.line(
        (margin_left, margin_top, margin_left, height - margin_bottom),
        fill="black",
        width=2,
    )
    draw.line(
        (
            margin_left,
            height - margin_bottom,
            width - margin_right,
            height - margin_bottom,
        ),
        fill="black",
        width=2,
    )

    for detector_index, detector_id in enumerate(detector_ids):
        y = spectra[detector_index]
        points = []
        for channel, value in zip(channels, y, strict=False):
            px = (
                margin_left
                + (float(channel) - x_min) / max(x_max - x_min, 1.0) * plot_width
            )
            py = height - margin_bottom - max(float(value), 0.0) / maximum * plot_height
            points.append((px, py))
        draw.line(points, fill=colors[detector_index % len(colors)], width=2)
        draw.text(
            (margin_left + 10, margin_top + detector_index * 18),
            detector_id,
            fill=colors[detector_index % len(colors)],
        )
    draw.text((width // 2 - 80, height - 30), "Detector channel", fill="black")
    draw.text((margin_left, 12), "Aggregate registered detector spectra", fill="black")
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(path)
    return path


def run_xanes_diagnostics(
    store_path: Path,
    shift_root: Path | None = None,
    output_directory: Path | None = None,
) -> dict:
    store_path = Path(store_path).resolve()
    if shift_root is None:
        shift_root = store_path.parent / "energy_detector_shifts"
    if output_directory is None:
        output_directory = store_path.parent / "diagnostics"
    output_directory = Path(output_directory)
    output_directory.mkdir(parents=True, exist_ok=True)

    dataset = xr.open_zarr(str(store_path), consolidated=True, chunks=None)
    try:
        quality = collect_registration_quality(dataset, Path(shift_root))
        channels, spectra = aggregate_detector_spectra(dataset)
        detector_ids = [str(value) for value in dataset.detector.values]
        energies = [float(value) for value in dataset.incident_energy.values]
        contact_sheet = write_energy_contact_sheet(
            dataset, output_directory / "registered_energy_contact_sheet.png"
        )
        spectral_plot = write_spectral_plot(
            channels,
            spectra,
            detector_ids,
            output_directory / "aggregate_detector_spectra.png",
        )
    finally:
        dataset.close()

    quality_csv = output_directory / "xanes_registration_quality.csv"
    with quality_csv.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(quality[0]))
        writer.writeheader()
        writer.writerows(quality)

    spectra_csv = output_directory / "aggregate_detector_spectra.csv"
    with spectra_csv.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream)
        writer.writerow(["detector_channel", *detector_ids])
        for channel_index, channel in enumerate(channels):
            writer.writerow(
                [
                    int(channel),
                    *[
                        float(spectra[d, channel_index])
                        for d in range(len(detector_ids))
                    ],
                ]
            )

    summary = {
        "store": str(store_path),
        "incident_energy_count": len(energies),
        "incident_energies_ev": energies,
        "detectors": detector_ids,
        "quality_record_count": len(quality),
        "warning_record_count": sum(
            bool(record["warning_flags"]) for record in quality
        ),
        "boundary_hit_total": sum(record["boundary_hit_count"] for record in quality),
        "nonpositive_gain_total": sum(
            record["nonpositive_gain_count"] for record in quality
        ),
        "nonfinite_total": sum(record["nonfinite_count"] for record in quality),
        "minimum_valid_pixel_fraction": min(
            record["valid_pixel_fraction"] for record in quality
        ),
        "thresholds": {
            "boundary_absolute_shift_pixels": BOUNDARY_THRESHOLD,
            "nonpositive_gain": WEAK_GAIN_THRESHOLD,
        },
        "outputs": {
            "registration_quality_csv": str(quality_csv),
            "aggregate_detector_spectra_csv": str(spectra_csv),
            "aggregate_detector_spectra_png": str(spectral_plot),
            "registered_energy_contact_sheet": str(contact_sheet),
        },
    }
    summary_path = output_directory / "xanes_registration_quality.json"
    summary_path.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    return summary
