"""Clang/LLVM C++17 toolchain discovery for Windows, Linux, and macOS."""

from __future__ import annotations

import os
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class ClangToolchainInfo:
    available: bool
    binary_path: str | None
    version_text: str
    target_triple: str | None
    is_ndk_clang: bool
    error: str | None = None


def _candidate_clang_paths(configured_path: str | None) -> list[Path]:
    candidates: list[Path] = []
    if configured_path and configured_path.strip():
        candidates.append(Path(configured_path.strip()))

    for name in ("clang++", "clang"):
        found = shutil.which(name)
        if found:
            candidates.append(Path(found))

    windows_defaults = [
        Path(r"C:\Program Files\LLVM\bin\clang++.exe"),
        Path(r"C:\Program Files (x86)\LLVM\bin\clang++.exe"),
        Path(r"C:\msys64\ucrt64\bin\clang++.exe"),
        Path(r"C:\msys64\mingw64\bin\clang++.exe"),
    ]
    candidates.extend(windows_defaults)

    # Check Android NDK LLVM toolchains (verified Clang 17+ with bundled libc++ headers)
    android_home = os.environ.get("ANDROID_HOME") or os.environ.get("ANDROID_SDK_ROOT")
    sdk_roots = [Path(android_home)] if android_home else []
    user_local_sdk = Path.home() / "AppData" / "Local" / "Android" / "Sdk"
    if user_local_sdk.exists():
        sdk_roots.append(user_local_sdk)

    for sdk in sdk_roots:
        ndk_dir = sdk / "ndk"
        if ndk_dir.exists():
            for ndk_ver in sorted(ndk_dir.iterdir(), reverse=True):
                for prebuilt in ("windows-x86_64", "linux-x86_64", "darwin-x86_64", "darwin-arm64"):
                    exe = "clang++.exe" if os.name == "nt" else "clang++"
                    p = ndk_ver / "toolchains" / "llvm" / "prebuilt" / prebuilt / "bin" / exe
                    candidates.append(p)

    seen: set[str] = set()
    unique: list[Path] = []
    for c in candidates:
        key = str(c).lower()
        if key not in seen:
            seen.add(key)
            unique.append(c)
    return unique


def discover_clang_toolchain(
    configured_path: str | None = None,
    configured_target: str | None = None,
) -> ClangToolchainInfo:
    """Locate a working C++17 Clang compiler and inspect its version and target."""
    for candidate in _candidate_clang_paths(configured_path):
        if not candidate.exists() or not candidate.is_file():
            continue
        try:
            proc = subprocess.run(
                [str(candidate), "--version"],
                capture_output=True,
                text=True,
                timeout=8,
                shell=False,
                check=False,
            )
            if proc.returncode != 0:
                continue
            first_line = (proc.stdout or proc.stderr or "").splitlines()[0].strip()
            is_ndk = "Android" in first_line or "ndk" in str(candidate).lower()
            target = configured_target.strip() if configured_target and configured_target.strip() else None
            if not target and is_ndk:
                target = "x86_64-linux-android34"
            return ClangToolchainInfo(
                available=True,
                binary_path=str(candidate),
                version_text=first_line,
                target_triple=target,
                is_ndk_clang=is_ndk,
            )
        except (OSError, subprocess.SubprocessError) as exc:
            last_err = str(exc)
            continue

    return ClangToolchainInfo(
        available=False,
        binary_path=None,
        version_text="",
        target_triple=None,
        is_ndk_clang=False,
        error="No compatible Clang/LLVM C++17 binary found on PATH, standard LLVM paths, or Android NDK.",
    )
