from __future__ import annotations

import zipfile
from pathlib import Path

import pytest

from fireline.data.safe_zip import UnsafeArchiveError, extract_validated, validate_members


def test_rejects_zip_slip_path(tmp_path: Path) -> None:
    archive_path = tmp_path / "bad.zip"
    with zipfile.ZipFile(archive_path, "w") as archive:
        archive.writestr("../escape.csv", "x\n1\n")
    with zipfile.ZipFile(archive_path) as archive:
        with pytest.raises(UnsafeArchiveError, match="unsafe archive path"):
            validate_members(archive, {"../escape.csv"})


def test_rejects_unexpected_members(tmp_path: Path) -> None:
    archive_path = tmp_path / "unexpected.zip"
    with zipfile.ZipFile(archive_path, "w") as archive:
        archive.writestr("extra.csv", "x\n1\n")
    with zipfile.ZipFile(archive_path) as archive:
        with pytest.raises(UnsafeArchiveError, match="members differ"):
            validate_members(archive, {"expected.csv"})


def test_rejects_symlinked_destination_parent(tmp_path: Path) -> None:
    archive_path = tmp_path / "dataset.zip"
    with zipfile.ZipFile(archive_path, "w") as archive:
        archive.writestr("nested/data.csv", "x\n1\n")
    destination = tmp_path / "raw"
    outside = tmp_path / "outside"
    destination.mkdir()
    outside.mkdir()
    (destination / "nested").symlink_to(outside, target_is_directory=True)

    with pytest.raises(UnsafeArchiveError, match="crosses a symbolic link"):
        extract_validated(archive_path, destination, {"nested/data.csv"})
    assert not (outside / "data.csv").exists()
