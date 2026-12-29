"""Unit tests for C++17 source path validation and safe archive extraction."""

from __future__ import annotations

import io
import sys
import zipfile
from pathlib import Path

import pytest

API_ROOT = Path(__file__).resolve().parents[2] / "services" / "api"
if str(API_ROOT) not in sys.path:
    sys.path.insert(0, str(API_ROOT))

from app.core.security import (  # noqa: E402
    UnsafePathError,
    UnsupportedFileError,
    extract_safe_cpp_archive,
    normalize_relative_cpp_path,
)


def test_normalize_relative_cpp_path_valid() -> None:
    assert normalize_relative_cpp_path("src\\loan.cpp") == "src/loan.cpp"
    assert normalize_relative_cpp_path("include/rules.hpp") == "include/rules.hpp"


@pytest.mark.parametrize("bad_path", ["../secret.cpp", "src/../../etc/passwd.cpp", "/abs/file.cpp", "C:\\evil.cpp"])
def test_normalize_rejects_traversal_and_absolute(bad_path: str) -> None:
    with pytest.raises(UnsafePathError):
        normalize_relative_cpp_path(bad_path)


def test_normalize_rejects_unsupported_extension() -> None:
    with pytest.raises(UnsupportedFileError):
        normalize_relative_cpp_path("scripts/run.py")


def test_zip_slip_rejected() -> None:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("../../escape.cpp", "int main() { return 0; }")
    with pytest.raises(UnsafePathError):
        extract_safe_cpp_archive(buf.getvalue(), max_total_bytes=1_000_000, max_file_bytes=100_000, max_files=20)


def test_zip_valid_cpp_extraction() -> None:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("src/loan.cpp", "bool approveLoan(int c) { return c >= 700; }")
        zf.writestr("include/loan.hpp", "bool approveLoan(int c);")
        zf.writestr("README.md", "# ignored non-cpp")
    extracted, skipped = extract_safe_cpp_archive(
        buf.getvalue(), max_total_bytes=1_000_000, max_file_bytes=100_000, max_files=20
    )
    assert [name for name, _ in extracted] == ["src/loan.cpp", "include/loan.hpp"]
    assert skipped == ["README.md"]
