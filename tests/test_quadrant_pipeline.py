from pathlib import Path

import pytest

from transform_pipeline.quadrant_cli import default_four_quadrant_root
from transform_pipeline.quadrant_pipeline import discover_quadrant_directories


def create_quadrant(root: Path, name: str, detector_count: int = 4) -> Path:
    directory = root / name
    directory.mkdir()
    (directory / f"{name}.h5").write_bytes(b"h5")
    for detector in range(1, detector_count + 1):
        (directory / f"sdd{detector}_0.bin").write_bytes(b"sdd")
    return directory


def test_discover_quadrants_uses_immediate_processable_children(tmp_path: Path) -> None:
    first = create_quadrant(tmp_path, "190607_NCoT_19_SW")
    second = create_quadrant(tmp_path, "192137_NCoT_19_SE")
    (tmp_path / "stitched_output").mkdir()
    (tmp_path / "notes").mkdir()
    assert discover_quadrant_directories(tmp_path) == (first, second)


def test_discovery_requires_at_least_two_quadrants(tmp_path: Path) -> None:
    create_quadrant(tmp_path, "190607_NCoT_19_SW")
    with pytest.raises(ValueError, match="at least two"):
        discover_quadrant_directories(tmp_path)


def test_default_four_quadrant_root_is_current() -> None:
    assert default_four_quadrant_root().name == "Testmodel_4_quadrant"


def test_incomplete_quadrant_is_not_silently_skipped(tmp_path: Path) -> None:
    create_quadrant(tmp_path, "complete")
    create_quadrant(tmp_path, "incomplete", detector_count=3)
    with pytest.raises(ValueError, match="expected one .h5 and 4 detector files"):
        discover_quadrant_directories(tmp_path)


def test_detector_sets_must_match(tmp_path: Path) -> None:
    create_quadrant(tmp_path, "first", detector_count=1)
    second = create_quadrant(tmp_path, "second", detector_count=1)
    (second / "sdd1_0.bin").rename(second / "sdd2_0.bin")
    with pytest.raises(ValueError, match="differ between quadrants"):
        discover_quadrant_directories(tmp_path, expected_detector_count=1)


def test_existing_quadrant_output_is_not_overwritten_without_permission(
    tmp_path: Path,
) -> None:
    from transform_pipeline.quadrant_pipeline import run_quadrant_pipeline

    first = create_quadrant(tmp_path, "first")
    create_quadrant(tmp_path, "second")
    output = first / "prototype_output"
    output.mkdir()
    sentinel = output / "keep.txt"
    sentinel.write_text("keep", encoding="utf-8")
    with pytest.raises(FileExistsError, match="Quadrant output already exists"):
        run_quadrant_pipeline(tmp_path)
    assert sentinel.read_text(encoding="utf-8") == "keep"
