"""Conservative ZIP handling for untrusted dataset archives."""

from __future__ import annotations

import shutil
import stat
import tempfile
import zipfile
from pathlib import Path, PurePosixPath

MAX_MEMBER_BYTES = 100 * 1024 * 1024
MAX_TOTAL_BYTES = 500 * 1024 * 1024


class UnsafeArchiveError(ValueError):
    """Raised when an archive could write outside its destination or exhaust resources."""


def validate_members(archive: zipfile.ZipFile, expected: set[str]) -> list[zipfile.ZipInfo]:
    infos = archive.infolist()
    names = {item.filename for item in infos}
    if names != expected or len(infos) != len(expected):
        raise UnsafeArchiveError(f"archive members differ from schema: {sorted(names ^ expected)}")
    if sum(item.file_size for item in infos) > MAX_TOTAL_BYTES:
        raise UnsafeArchiveError("archive exceeds uncompressed size limit")
    for item in infos:
        path = PurePosixPath(item.filename)
        mode = item.external_attr >> 16
        if path.is_absolute() or ".." in path.parts or "\\" in item.filename:
            raise UnsafeArchiveError(f"unsafe archive path: {item.filename}")
        if item.file_size > MAX_MEMBER_BYTES:
            raise UnsafeArchiveError(f"member exceeds size limit: {item.filename}")
        if stat.S_ISLNK(mode):
            raise UnsafeArchiveError(f"symbolic links are not allowed: {item.filename}")
    return infos


def extract_validated(archive_path: Path, destination: Path, expected: set[str]) -> None:
    destination.mkdir(parents=True, exist_ok=True)
    base = destination.resolve()
    with zipfile.ZipFile(archive_path) as archive:
        for item in validate_members(archive, expected):
            target = base.joinpath(*PurePosixPath(item.filename).parts)
            target.parent.mkdir(parents=True, exist_ok=True)
            if not target.parent.resolve().is_relative_to(base):
                raise UnsafeArchiveError(f"archive path crosses a symbolic link: {item.filename}")
            with (
                archive.open(item) as source,
                tempfile.NamedTemporaryFile(dir=target.parent, delete=False) as sink,
            ):
                temporary = Path(sink.name)
                try:
                    shutil.copyfileobj(source, sink)
                except Exception:
                    temporary.unlink(missing_ok=True)
                    raise
            temporary.replace(target)
