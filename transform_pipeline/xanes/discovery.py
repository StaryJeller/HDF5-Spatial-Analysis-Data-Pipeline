from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

ENERGY_PATTERN = re.compile(r"_(?P<whole>\d+)_(?P<fraction>\d+)eV$", re.IGNORECASE)


@dataclass(frozen=True)
class EnergyAcquisition:
    incident_energy_ev: float
    acquisition_index: int
    directory: Path
    csv_file: Path
    detector_files: tuple[Path, ...]


def parse_incident_energy(directory_name: str) -> float:
    match = ENERGY_PATTERN.search(directory_name)
    if match is None:
        raise ValueError(
            f"Cannot parse incident energy from directory: {directory_name}"
        )
    fraction_text = match.group("fraction")
    return float(match.group("whole")) + int(fraction_text) / (10 ** len(fraction_text))


def _csv_index(path: Path) -> int:
    match = re.fullmatch(r"mcc_flyer_(\d+)\.csv", path.name, flags=re.IGNORECASE)
    if match is None:
        raise ValueError(f"Unexpected flyer CSV name: {path.name}")
    return int(match.group(1))


def discover_stack_hdf5(stack_root: Path) -> Path:
    matches = sorted(Path(stack_root).glob("*_stack_data.h5"))
    if len(matches) != 1:
        raise ValueError(
            f"Expected exactly one *_stack_data.h5 in {stack_root}; "
            f"found {len(matches)}."
        )
    return matches[0]


def discover_energy_acquisitions(
    stack_root: Path,
    detector_pattern: str = "sdd*_0.bin",
    expected_detector_count: int = 4,
) -> tuple[EnergyAcquisition, ...]:
    stack_root = Path(stack_root).resolve()
    if not stack_root.is_dir():
        raise FileNotFoundError(stack_root)

    acquisitions = []
    malformed = []
    for directory in sorted(path for path in stack_root.iterdir() if path.is_dir()):
        if not directory.name.lower().endswith("ev"):
            continue
        try:
            energy = parse_incident_energy(directory.name)
        except ValueError:
            malformed.append(directory.name)
            continue
        csv_files = sorted(directory.glob("mcc_flyer_*.csv"))
        detector_files = tuple(sorted(directory.glob(detector_pattern)))
        if len(csv_files) != 1:
            raise ValueError(
                f"{directory.name}: expected one mcc_flyer_*.csv; "
                f"found {len(csv_files)}."
            )
        if len(detector_files) != expected_detector_count:
            raise ValueError(
                f"{directory.name}: expected {expected_detector_count} detector files; "
                f"found {len(detector_files)}."
            )
        sizes = {path.stat().st_size for path in detector_files}
        if len(sizes) != 1:
            raise ValueError(
                f"{directory.name}: detector binary sizes differ: {sorted(sizes)}"
            )
        acquisitions.append(
            EnergyAcquisition(
                incident_energy_ev=energy,
                acquisition_index=_csv_index(csv_files[0]),
                directory=directory,
                csv_file=csv_files[0],
                detector_files=detector_files,
            )
        )

    if malformed:
        raise ValueError("Malformed energy directories: " + ", ".join(malformed))
    if not acquisitions:
        raise ValueError(f"No energy acquisition directories found under {stack_root}.")

    acquisitions.sort(
        key=lambda item: (item.incident_energy_ev, item.acquisition_index)
    )
    energies = [item.incident_energy_ev for item in acquisitions]
    duplicates = sorted({value for value in energies if energies.count(value) > 1})
    if duplicates:
        raise ValueError(f"Duplicate incident energies detected: {duplicates}")
    indexes = [item.acquisition_index for item in acquisitions]
    if len(indexes) != len(set(indexes)):
        raise ValueError("Duplicate flyer acquisition indexes detected.")
    return tuple(acquisitions)


def select_acquisitions(
    acquisitions: tuple[EnergyAcquisition, ...],
    minimum_energy: float | None = None,
    maximum_energy: float | None = None,
    max_energies: int | None = None,
) -> tuple[EnergyAcquisition, ...]:
    selected = tuple(
        item
        for item in acquisitions
        if (minimum_energy is None or item.incident_energy_ev >= minimum_energy)
        and (maximum_energy is None or item.incident_energy_ev <= maximum_energy)
    )
    if max_energies is not None:
        if max_energies <= 0:
            raise ValueError("max_energies must be positive.")
        selected = selected[:max_energies]
    if not selected:
        raise ValueError("Energy selection produced no acquisitions.")
    return selected
