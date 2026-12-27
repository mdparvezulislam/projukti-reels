"""Tests for `scripts/fetch_three_vendor.py` local import rewriting and vendor checks."""

from __future__ import annotations

from pathlib import Path

from scripts.fetch_three_vendor import rewrite_local_imports, verify_vendor_dir


def test_rewrite_local_imports_replaces_bare_specifiers() -> None:
    src = (
        "import { Group, Loader } from 'three';\n"
        "import { mergeVertices } from '../utils/BufferGeometryUtils.js';\n"
    )
    out = rewrite_local_imports(src)
    assert "from './three.module.min.js'" in out
    assert "from './BufferGeometryUtils.js'" in out
    assert "from 'three'" not in out


def test_verify_vendor_dir_passes_for_existing_core_files() -> None:
    ok, issues = verify_vendor_dir(with_gltf=False)
    assert ok is True, issues


def test_verify_vendor_dir_flags_missing_and_bare_imports(tmp_path: Path) -> None:
    ok, issues = verify_vendor_dir(tmp_path, with_gltf=False)
    assert ok is False
    assert any("Missing vendor file" in m for m in issues)

    (tmp_path / "three.module.min.js").write_bytes(b"a" * 210_000)
    (tmp_path / "three.core.min.js").write_bytes(b"b" * 210_000)
    (tmp_path / "SVGLoader.js").write_text("import { Loader } from 'three';\n" + " " * 25_000, encoding="utf-8")
    ok2, issues2 = verify_vendor_dir(tmp_path, with_gltf=False)
    assert ok2 is False
    assert any("Bare 'three' import" in m for m in issues2)
