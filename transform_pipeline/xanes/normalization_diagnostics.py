from __future__ import annotations

import csv
import json
import shutil
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import xarray as xr
from PIL import Image, ImageDraw


@dataclass(frozen=True)
class EnergyWindow:
    name: str
    minimum_ev: float
    maximum_ev: float


PRE_EDGE_WINDOWS = (
    EnergyWindow("pre_270_274", 270.0, 274.0),
    EnergyWindow("pre_276_280", 276.0, 280.0),
)
POST_EDGE_WINDOWS = (
    EnergyWindow("post_305_312", 305.0, 312.0),
    EnergyWindow("post_313_320", 313.0, 320.0),
)

SELECTED_PRE_EDGE = PRE_EDGE_WINDOWS[0]
SELECTED_POST_EDGE = POST_EDGE_WINDOWS[0]


def _window_indices(energy: np.ndarray, window: EnergyWindow) -> np.ndarray:
    indexes = np.flatnonzero(
        (energy >= window.minimum_ev) & (energy <= window.maximum_ev)
    )
    if indexes.size < 3:
        raise ValueError(
            f"Window {window.name} contains {indexes.size} sampled energies; "
            "at least 3 are required."
        )
    return indexes


def _linear_fit_cube(
    energy: np.ndarray, data: np.ndarray, indexes: np.ndarray
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    x = energy[indexes].astype(np.float64)
    y = data[indexes].astype(np.float64)
    finite = np.isfinite(y)
    count = finite.sum(axis=0)
    usable = count >= 2
    slope = np.full(y.shape[1:], np.nan, dtype=np.float64)
    intercept = np.full(y.shape[1:], np.nan, dtype=np.float64)
    residual_rms = np.full(y.shape[1:], np.nan, dtype=np.float64)
    if not np.any(usable):
        return slope, intercept, residual_rms
    for row, column in zip(*np.nonzero(usable), strict=False):
        valid = finite[:, row, column]
        xv = x[valid]
        yv = y[valid, row, column]
        centered = xv - xv.mean()
        denominator = float(np.sum(centered * centered))
        if denominator <= 0:
            continue
        pixel_slope = float(np.sum(centered * (yv - yv.mean())) / denominator)
        pixel_intercept = float(yv.mean() - pixel_slope * xv.mean())
        fit = pixel_slope * xv + pixel_intercept
        slope[row, column] = pixel_slope
        intercept[row, column] = pixel_intercept
        residual_rms[row, column] = float(np.sqrt(np.mean((yv - fit) ** 2)))
    return slope, intercept, residual_rms


def evaluate_candidate(
    energy: np.ndarray,
    counts: np.ndarray,
    validity: np.ndarray,
    pre: EnergyWindow,
    post: EnergyWindow,
) -> tuple[dict, dict[str, np.ndarray]]:
    pre_indexes = _window_indices(energy, pre)
    post_indexes = _window_indices(energy, post)
    pre_slope, pre_intercept, pre_rms = _linear_fit_cube(energy, counts, pre_indexes)
    post_slope, post_intercept, post_rms = _linear_fit_cube(
        energy, counts, post_indexes
    )
    pre_baseline = (
        pre_slope[None, ...] * energy[:, None, None] + pre_intercept[None, ...]
    )
    reference_energy = 300.0
    pre_reference = pre_slope * reference_energy + pre_intercept
    post_reference = post_slope * reference_energy + post_intercept
    edge_jump = post_reference - pre_reference
    finite = (
        validity.all(axis=0)
        & np.isfinite(edge_jump)
        & np.isfinite(pre_rms)
        & np.isfinite(post_rms)
    )
    positive = finite & (edge_jump > 0)
    robust_scale = np.nanmedian(edge_jump[positive]) if np.any(positive) else np.nan
    quality = positive & (edge_jump >= max(robust_scale * 0.05, 0.0))
    normalized = np.full(counts.shape, np.nan, dtype=np.float32)
    if np.any(quality):
        normalized[:, quality] = (
            (counts[:, quality] - pre_baseline[:, quality]) / edge_jump[quality]
        ).astype(np.float32)
    average = np.nanmean(normalized, axis=(1, 2))
    record = {
        "candidate": f"{pre.name}__{post.name}",
        "pre_window": pre.name,
        "pre_min_ev": pre.minimum_ev,
        "pre_max_ev": pre.maximum_ev,
        "pre_energy_count": int(pre_indexes.size),
        "post_window": post.name,
        "post_min_ev": post.minimum_ev,
        "post_max_ev": post.maximum_ev,
        "post_energy_count": int(post_indexes.size),
        "positive_edge_jump_fraction": float(np.mean(positive)),
        "quality_pixel_fraction": float(np.mean(quality)),
        "median_edge_jump": float(np.nanmedian(edge_jump[positive]))
        if np.any(positive)
        else None,
        "median_pre_fit_rms": float(np.nanmedian(pre_rms[finite]))
        if np.any(finite)
        else None,
        "median_post_fit_rms": float(np.nanmedian(post_rms[finite]))
        if np.any(finite)
        else None,
        "reference_energy_ev": reference_energy,
    }
    arrays = {
        "normalized": normalized,
        "edge_jump": edge_jump.astype(np.float32),
        "pre_fit_rms": pre_rms.astype(np.float32),
        "post_fit_rms": post_rms.astype(np.float32),
        "quality_mask": quality,
        "average_spectrum": average,
    }
    return record, arrays


def _scale_map(values: np.ndarray, mask: np.ndarray) -> Image.Image:
    valid = mask & np.isfinite(values)
    finite = values[valid]
    if finite.size == 0:
        return Image.new("L", (values.shape[1], values.shape[0]), 0)
    low, high = np.percentile(finite, [2, 98])
    if high <= low:
        high = low + 1.0
    scaled = np.nan_to_num(np.clip((values - low) / (high - low), 0, 1), nan=0.0)
    output = np.rint(scaled * 255).astype(np.uint8)
    output[~valid] = 0
    return Image.fromarray(output, mode="L")


def _write_candidate_maps(results: list[tuple[dict, dict]], path: Path) -> Path:
    panel, label, gap = 220, 24, 8
    canvas = Image.new(
        "L", (3 * (panel + gap) - gap, len(results) * (panel + label + gap) - gap), 255
    )
    draw = ImageDraw.Draw(canvas)
    for row, (record, arrays) in enumerate(results):
        top = row * (panel + label + gap)
        maps = (
            ("edge jump", arrays["edge_jump"], arrays["quality_mask"]),
            ("pre RMS", arrays["pre_fit_rms"], np.isfinite(arrays["pre_fit_rms"])),
            ("post RMS", arrays["post_fit_rms"], np.isfinite(arrays["post_fit_rms"])),
        )
        for column, (name, values, mask) in enumerate(maps):
            left = column * (panel + gap)
            draw.text((left + 3, top + 4), f"{record['candidate']} {name}", fill=0)
            image = _scale_map(values, mask).resize(
                (panel, panel), Image.Resampling.NEAREST
            )
            canvas.paste(image, (left, top + label))
    path.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(path)
    return path


def _write_spectrum_overlay(
    energy: np.ndarray, results: list[tuple[dict, dict]], path: Path
) -> Path:
    width, height = 1200, 700
    left, right, top, bottom = 85, 35, 55, 70
    canvas = Image.new("RGB", (width, height), "white")
    draw = ImageDraw.Draw(canvas)
    draw.line((left, top, left, height - bottom), fill="black", width=2)
    draw.line(
        (left, height - bottom, width - right, height - bottom), fill="black", width=2
    )
    colors = ((31, 119, 180), (214, 39, 40), (44, 160, 44), (148, 103, 189))
    xmin, xmax = float(energy.min()), float(energy.max())
    plot_w, plot_h = width - left - right, height - top - bottom
    for index, (record, arrays) in enumerate(results):
        spectrum = arrays["average_spectrum"]
        finite = spectrum[np.isfinite(spectrum)]
        if finite.size == 0:
            continue
        lo, hi = float(finite.min()), float(finite.max())
        norm = np.zeros_like(spectrum) if hi <= lo else (spectrum - lo) / (hi - lo)
        points = [
            (
                left + (float(e) - xmin) / max(xmax - xmin, 1e-12) * plot_w,
                height - bottom - float(v) * plot_h,
            )
            for e, v in zip(energy, norm, strict=False)
            if np.isfinite(v)
        ]
        draw.line(points, fill=colors[index % len(colors)], width=3)
        draw.text(
            (left + 10, top + index * 20),
            record["candidate"],
            fill=colors[index % len(colors)],
        )
    draw.text(
        (left, 18),
        "Candidate baseline-normalized average spectra; independently scaled",
        fill="black",
    )
    draw.text((width // 2 - 80, height - 28), "Incident energy (eV)", fill="black")
    path.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(path)
    return path


def run_normalization_window_diagnostics(
    source_store: Path,
    output_directory: Path | None = None,
) -> dict:
    source_store = Path(source_store).resolve()
    output_directory = Path(
        output_directory
        or source_store.parent / "xanes_normalization_window_diagnostics"
    )
    output_directory.mkdir(parents=True, exist_ok=True)
    source = xr.open_zarr(str(source_store), consolidated=True, chunks=None)
    try:
        energy = np.asarray(source.incident_energy.values, dtype=np.float64)
        counts = np.asarray(source.sdd3_primary_peak_counts.values, dtype=np.float64)
        validity = np.asarray(source.sdd3_validity_mask.values, dtype=bool)
        x = np.asarray(source.x.values)
        y = np.asarray(source.y.values)
    finally:
        source.close()
    results = []
    for pre in PRE_EDGE_WINDOWS:
        for post in POST_EDGE_WINDOWS:
            results.append(evaluate_candidate(energy, counts, validity, pre, post))
    records = [item[0] for item in results]
    metrics_path = output_directory / "normalization_candidate_metrics.csv"
    with metrics_path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(records[0]))
        writer.writeheader()
        writer.writerows(records)
    maps = _write_candidate_maps(
        results, output_directory / "normalization_candidate_maps.png"
    )
    spectra = _write_spectrum_overlay(
        energy, results, output_directory / "normalization_candidate_spectra.png"
    )
    comparison = xr.Dataset(
        coords={
            "candidate": [record["candidate"] for record in records],
            "incident_energy": energy,
            "y": y,
            "x": x,
        }
    )
    comparison["normalized_candidate"] = (
        ("candidate", "incident_energy", "y", "x"),
        np.stack([item[1]["normalized"] for item in results]),
    )
    comparison["edge_jump"] = (
        ("candidate", "y", "x"),
        np.stack([item[1]["edge_jump"] for item in results]),
    )
    comparison["quality_mask"] = (
        ("candidate", "y", "x"),
        np.stack([item[1]["quality_mask"] for item in results]),
    )
    comparison.attrs.update(
        {
            "status": "diagnostic comparison only; no final normalization selected",
            "source_store": str(source_store),
            "interesting_peak_region": (
                "approximately 283-290 eV excluded from all baseline windows"
            ),
            "smoothing": "none",
        }
    )
    comparison_store = output_directory / "norm_candidates.zarr"
    if comparison_store.exists():
        shutil.rmtree(comparison_store)
    temporary_store = output_directory / "norm_candidates.tmp.zarr"
    if temporary_store.exists():
        shutil.rmtree(temporary_store)
    encoding = {
        "normalized_candidate": {"chunks": (1, 16, min(24, len(y)), min(24, len(x)))},
        "edge_jump": {"chunks": (1, min(24, len(y)), min(24, len(x)))},
        "quality_mask": {"chunks": (1, min(24, len(y)), min(24, len(x)))},
    }
    comparison.to_zarr(
        str(temporary_store),
        mode="w",
        consolidated=True,
        zarr_format=2,
        encoding=encoding,
    )
    temporary_store.replace(comparison_store)
    payload = {
        "source_store": str(source_store),
        "candidate_count": len(records),
        "pre_edge_windows": [w.__dict__ for w in PRE_EDGE_WINDOWS],
        "post_edge_windows": [w.__dict__ for w in POST_EDGE_WINDOWS],
        "status": "diagnostic only; no final normalization selected",
        "peak_region_protected": "283-290 eV",
        "smoothing": "none",
        "candidates": records,
        "outputs": {
            "metrics_csv": str(metrics_path),
            "candidate_maps": str(maps),
            "candidate_spectra": str(spectra),
            "comparison_store": str(comparison_store),
        },
    }
    summary = output_directory / "normalization_window_diagnostics.json"
    summary.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    comparison.close()
    return payload
