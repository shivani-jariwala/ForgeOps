#!/usr/bin/env python3
"""
Content-Addressable Build Cache
Stores compiled artifacts keyed by SHA-256 hash of their source files.
"""

import hashlib
import shutil
from pathlib import Path
from typing import Optional, Tuple

WORKSPACE_ROOT = Path(__file__).resolve().parent.parent
CACHE_DIR = WORKSPACE_ROOT / ".build_cache"
BAZEL_BIN = WORKSPACE_ROOT / "bazel-bin"


def _ensure_cache_dir() -> None:
    CACHE_DIR.mkdir(exist_ok=True)


def hash_source(source_path: Path) -> str:
    """Compute SHA-256 of a source file's contents."""
    h = hashlib.sha256()
    with open(source_path, "rb") as f:
        for chunk in iter(lambda: f.read(8192), b""):
            h.update(chunk)
    return h.hexdigest()


def target_to_source(target: str) -> Path:
    """Map a Bazel label like //services:auth_service to its .cpp source path."""
    # //services:auth_service → services/auth_service
    label = target.lstrip("/").replace(":", "/")
    return WORKSPACE_ROOT / f"{label}.cpp"


def target_to_artifact(target: str) -> Path:
    """Map a Bazel label to its compiled binary in bazel-bin/."""
    label = target.lstrip("/").replace(":", "/")
    return BAZEL_BIN / label


def cache_key_dir(content_hash: str) -> Path:
    return CACHE_DIR / content_hash


def lookup(target: str) -> Tuple[bool, str]:
    """
    Check if a cached artifact exists for this target's current source content.
    Returns (is_hit, content_hash).
    """
    _ensure_cache_dir()
    source = target_to_source(target)
    if not source.exists():
        return False, ""

    content_hash = hash_source(source)
    artifact_name = target.split(":")[-1]
    cached_artifact = cache_key_dir(content_hash) / artifact_name

    return cached_artifact.is_file(), content_hash


def restore(target: str, content_hash: str) -> Path:
    """
    Return the path to the cached artifact. Bazel's bazel-bin/ is managed
    by Bazel itself, so we don't copy back into it. The cached binary in
    .build_cache/ is the authoritative copy on a cache hit.
    """
    artifact_name = target.split(":")[-1]
    return cache_key_dir(content_hash) / artifact_name


def store(target: str, content_hash: str) -> Optional[Path]:
    """
    Copy a freshly built artifact from bazel-bin/ into the cache.
    Returns the cached path, or None if the artifact wasn't found.
    """
    _ensure_cache_dir()
    artifact = target_to_artifact(target)
    if not artifact.is_file():
        return None

    artifact_name = target.split(":")[-1]
    dest_dir = cache_key_dir(content_hash)
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / artifact_name
    shutil.copy2(artifact, dest)
    return dest


def cache_stats() -> dict:
    """Return basic stats about the cache directory."""
    _ensure_cache_dir()
    entries = [p for p in CACHE_DIR.iterdir() if p.is_dir()]
    total_size = sum(f.stat().st_size for d in entries for f in d.iterdir() if f.is_file())
    return {
        "entries": len(entries),
        "total_size_bytes": total_size,
        "total_size_mb": round(total_size / (1024 * 1024), 2),
    }
