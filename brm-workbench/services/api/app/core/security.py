"""Security, path validation, safe archive extraction, and cryptographic hashing."""

from __future__ import annotations

import hashlib
import io
import json
import stat
import zipfile
from pathlib import Path, PurePosixPath
from typing import Any

ALLOWED_CPP_EXTENSIONS = {".cpp", ".cc", ".cxx", ".h", ".hpp", ".hh", ".hxx"}


class UnsafePathError(ValueError):
    """Raised when a supplied source path or archive member escapes the sandbox."""


class UnsupportedFileError(ValueError):
    """Raised when a file violates C++17 extension or size constraints."""


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def sha256_json(payload: Any) -> str:
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return sha256_text(canonical)


def normalize_relative_cpp_path(raw_path: str) -> str:
    """Validate and normalize a relative C++ source path without allowing traversal."""
    if not raw_path or "\x00" in raw_path:
        raise UnsafePathError("Empty or null-byte path is not permitted.")

    cleaned = raw_path.replace("\\", "/").strip()
    if cleaned.startswith("/") or (len(cleaned) >= 2 and cleaned[1] == ":"):
        raise UnsafePathError(f"Absolute paths are not allowed: {raw_path}")

    posix = PurePosixPath(cleaned)
    parts = [part for part in posix.parts if part not in ("", ".")]
    if not parts or any(part == ".." for part in parts):
        raise UnsafePathError(f"Path traversal is not allowed: {raw_path}")

    rel = PurePosixPath(*parts)
    if rel.suffix.lower() not in ALLOWED_CPP_EXTENSIONS:
        raise UnsupportedFileError(
            f"Unsupported extension '{rel.suffix}' for '{raw_path}'. "
            f"Allowed: {sorted(ALLOWED_CPP_EXTENSIONS)}"
        )
    return rel.as_posix()


def resolve_safe_target(root_dir: Path, relative_path: str) -> Path:
    """Resolve a normalized relative path inside root_dir and verify containment."""
    root_resolved = root_dir.resolve()
    target = (root_resolved / relative_path).resolve()
    try:
        target.relative_to(root_resolved)
    except ValueError as exc:
        raise UnsafePathError(f"Resolved path escapes workspace root: {relative_path}") from exc
    return target


def extract_safe_cpp_archive(
    archive_bytes: bytes,
    max_total_bytes: int,
    max_file_bytes: int,
    max_files: int,
) -> tuple[list[tuple[str, str]], list[str]]:
    """
    Safely extract C++17 source/header files in-memory from a ZIP archive.
    Returns ([(relative_path, utf8_content), ...], skipped_entries).
    Rejects path traversal, symlinks, and oversized payloads.
    """
    if len(archive_bytes) > max_total_bytes:
        raise UnsupportedFileError(f"Archive exceeds maximum allowed size ({max_total_bytes} bytes).")

    extracted: list[tuple[str, str]] = []
    skipped: list[str] = []
    total_uncompressed = 0

    try:
        zf = zipfile.ZipFile(io.BytesIO(archive_bytes), "r")
    except zipfile.BadZipFile as exc:
        raise UnsupportedFileError("Uploaded file is not a valid ZIP archive.") from exc

    with zf:
        infos = zf.infolist()
        if len(infos) > max_files:
            raise UnsupportedFileError(f"Archive contains {len(infos)} entries (limit {max_files}).")

        for info in infos:
            if info.is_dir():
                continue

            # Reject symlinks encoded in POSIX external attributes
            unix_mode = (info.external_attr >> 16) & 0o170000
            if unix_mode == stat.S_IFLNK:
                raise UnsafePathError(f"Symbolic links are rejected in archives: {info.filename}")

            raw_name = info.filename.replace("\\", "/")
            if raw_name.startswith("/") or (len(raw_name) >= 2 and raw_name[1] == ":"):
                raise UnsafePathError(f"Unsafe absolute path in archive: {info.filename}")

            parts = [p for p in PurePosixPath(raw_name).parts if p not in ("", ".")]
            if not parts or any(p == ".." for p in parts):
                raise UnsafePathError(f"Unsafe traversal path in archive: {info.filename}")

            if info.file_size > max_file_bytes:
                raise UnsupportedFileError(
                    f"Archive entry '{info.filename}' exceeds per-file limit ({max_file_bytes} bytes)."
                )

            total_uncompressed += info.file_size
            if total_uncompressed > max_total_bytes:
                raise UnsupportedFileError(
                    f"Archive total uncompressed size exceeds limit ({max_total_bytes} bytes)."
                )

            posix_path = PurePosixPath(*parts)
            if posix_path.suffix.lower() not in ALLOWED_CPP_EXTENSIONS:
                skipped.append(posix_path.as_posix())
                continue

            with zf.open(info, "r") as handle:
                raw_content = handle.read(max_file_bytes + 1)
                if len(raw_content) > max_file_bytes:
                    raise UnsupportedFileError(
                        f"Decompressed entry '{info.filename}' exceeds limit ({max_file_bytes} bytes)."
                    )

            text = raw_content.decode("utf-8", errors="replace")
            extracted.append((posix_path.as_posix(), text))

    return extracted, skipped
