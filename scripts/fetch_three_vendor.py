#!/usr/bin/env python3
"""Fetch and verify pinned offline Three.js ES module vendor files (zero npm/Node required).

Downloads pinned `three@0.172.0` bundles from jsDelivr into `engine/vendor/three/`
and rewrites bare `'three'` specifiers to `'./three.module.min.js'` so local HTTP
serving works cleanly without an import map or internet access during rendering.

Usage:
    uv run python scripts/fetch_three_vendor.py           # download missing files
    uv run python scripts/fetch_three_vendor.py --check   # verify existing vendor files
    uv run python scripts/fetch_three_vendor.py --force   # re-download all files
"""

from __future__ import annotations

import argparse
import hashlib
import re
import sys
import urllib.request
from pathlib import Path

THREE_VERSION = "0.172.0"
CDN_BASE = f"https://cdn.jsdelivr.net/npm/three@{THREE_VERSION}"
DEFAULT_VENDOR_DIR = Path(__file__).resolve().parent.parent / "engine" / "vendor" / "three"

# (local_filename, cdn_rel_path, min_expected_bytes)
CORE_FILES: tuple[tuple[str, str, int], ...] = (
    ("three.module.min.js", "build/three.module.min.js", 200_000),
    ("three.core.min.js", "build/three.core.min.js", 200_000),
    ("SVGLoader.js", "examples/jsm/loaders/SVGLoader.js", 20_000),
)

GLTF_FILES: tuple[tuple[str, str, int], ...] = (
    ("BufferGeometryUtils.js", "examples/jsm/utils/BufferGeometryUtils.js", 10_000),
    ("GLTFLoader.js", "examples/jsm/loaders/GLTFLoader.js", 50_000),
)

_BARE_THREE_IMPORT_RE = re.compile(r"""(from\s+)(['"])three\2""")
_UTILS_IMPORT_RE = re.compile(r"""(from\s+)(['"])\.\./utils/BufferGeometryUtils\.js\2""")


def rewrite_local_imports(js_text: str) -> str:
    """Rewrite bare CDN ES module specifiers to local sibling paths."""
    out = _BARE_THREE_IMPORT_RE.sub(r"\1'./three.module.min.js'", js_text)
    out = _UTILS_IMPORT_RE.sub(r"\1'./BufferGeometryUtils.js'", out)
    return out


def verify_vendor_dir(
    vendor_dir: Path = DEFAULT_VENDOR_DIR,
    *,
    with_gltf: bool = False,
) -> tuple[bool, list[str]]:
    """Verify required Three.js vendor files exist, meet size floors, and have local imports."""
    targets = CORE_FILES + (GLTF_FILES if with_gltf else ())
    issues: list[str] = []
    for name, _rel, min_bytes in targets:
        fp = vendor_dir / name
        if not fp.exists():
            issues.append(f"Missing vendor file: {fp}")
            continue
        data = fp.read_bytes()
        if len(data) < min_bytes:
            issues.append(f"Truncated vendor file: {fp} ({len(data)} < {min_bytes} bytes)")
            continue
        if name.endswith(".js") and name not in {"three.module.min.js", "three.core.min.js"}:
            txt = data.decode("utf-8", errors="ignore")
            if _BARE_THREE_IMPORT_RE.search(txt):
                issues.append(f"Bare 'three' import found in {fp} (expected './three.module.min.js')")
    return len(issues) == 0, issues


def fetch_three_vendor(
    vendor_dir: Path = DEFAULT_VENDOR_DIR,
    *,
    force: bool = False,
    with_gltf: bool = False,
    timeout_sec: float = 30.0,
) -> list[dict[str, object]]:
    """Download pinned Three.js vendor files into `vendor_dir` and return summary entries."""
    vendor_dir.mkdir(parents=True, exist_ok=True)
    targets = CORE_FILES + (GLTF_FILES if with_gltf else ())
    results: list[dict[str, object]] = []

    for name, rel_path, min_bytes in targets:
        dest = vendor_dir / name
        if dest.exists() and not force and dest.stat().st_size >= min_bytes:
            digest = hashlib.sha256(dest.read_bytes()).hexdigest()[:16]
            results.append({"file": name, "status": "ok_cached", "bytes": dest.stat().st_size, "sha256": digest})
            continue

        url = f"{CDN_BASE}/{rel_path}"
        req = urllib.request.Request(url, headers={"User-Agent": "projukti-reels-vendor-fetch/1.0"})
        with urllib.request.urlopen(req, timeout=timeout_sec) as resp:
            raw = resp.read()
        if len(raw) < min_bytes:
            raise RuntimeError(f"Downloaded {name} too small ({len(raw)} < {min_bytes} bytes) from {url}")

        if name not in {"three.module.min.js", "three.core.min.js"}:
            text = rewrite_local_imports(raw.decode("utf-8"))
            raw = text.encode("utf-8")

        tmp = dest.with_suffix(dest.suffix + ".tmp")
        tmp.write_bytes(raw)
        tmp.replace(dest)
        digest = hashlib.sha256(raw).hexdigest()[:16]
        results.append({"file": name, "status": "downloaded", "bytes": len(raw), "sha256": digest})

    ok, issues = verify_vendor_dir(vendor_dir, with_gltf=with_gltf)
    if not ok:
        raise RuntimeError("Vendor verification failed: " + "; ".join(issues))
    return results


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=f"Fetch pinned three@{THREE_VERSION} vendor files.")
    parser.add_argument("--vendor-dir", type=Path, default=DEFAULT_VENDOR_DIR)
    parser.add_argument("--check", action="store_true", help="Only verify existing files without downloading.")
    parser.add_argument("--force", action="store_true", help="Re-download all files even if already present.")
    parser.add_argument("--with-gltf", action="store_true", help="Also fetch GLTFLoader.js and BufferGeometryUtils.js.")
    args = parser.parse_args(argv)

    if args.check:
        ok, issues = verify_vendor_dir(args.vendor_dir, with_gltf=args.with_gltf)
        if ok:
            print(f"OK: three@{THREE_VERSION} vendor files verified in {args.vendor_dir}")
            return 0
        for issue in issues:
            print(f"ERROR: {issue}", file=sys.stderr)
        return 1

    entries = fetch_three_vendor(args.vendor_dir, force=args.force, with_gltf=args.with_gltf)
    for item in entries:
        print(f"[{item['status']}] {item['file']} ({item['bytes']} bytes, sha256={item['sha256']}...)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
