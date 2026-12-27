"""Python bridge to Google `three-live-cli` (Apache 2.0, pure-Rust Boa sandbox).

Provides zero-GPU, zero-Chromium spatial validation (`TL100-TL606`), WCAG contrast
checks, `.glb` export, and orthographic contact-sheet rendering for AI-generated
Three.js scene specs BEFORE expensive Playwright WebGL2 MP4 rendering.
"""

from __future__ import annotations

import re
import subprocess
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from core.config import settings

DEFAULT_CLI_PATH = settings.root_dir / "bin" / "three-live-cli"


@dataclass
class ThreeLiveReport:
    available: bool
    ok: bool
    codes: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    meshes: int = 0
    vertices: int = 0
    raw_output: str = ""


def resolve_three_live_bin(cli_path: Path | None = None) -> Path | None:
    cand = cli_path or DEFAULT_CLI_PATH
    if cand.exists() and cand.is_file():
        return cand
    return None


def three_live_available(cli_path: Path | None = None) -> bool:
    return resolve_three_live_bin(cli_path) is not None


def _parse_validate_output(text: str, returncode: int) -> ThreeLiveReport:
    codes = re.findall(r"\[(TL\d{3})\]", text)
    warnings = [ln.strip() for ln in text.splitlines() if "WARNING" in ln and "[TL" in ln]
    errors = [ln.strip() for ln in text.splitlines() if "ERROR" in ln and "[TL" in ln]
    m_mesh = re.search(r"Meshes:\s*(\d+)", text)
    m_vert = re.search(r"Vertices:\s*(\d+)", text)
    ok = returncode == 0 and len(errors) == 0
    return ThreeLiveReport(
        available=True,
        ok=ok,
        codes=codes,
        warnings=warnings,
        errors=errors,
        meshes=int(m_mesh.group(1)) if m_mesh else 0,
        vertices=int(m_vert.group(1)) if m_vert else 0,
        raw_output=text.strip()[:2000],
    )


def validate_three_js_scene(
    js_code: str,
    *,
    cli_path: Path | None = None,
    timeout_sec: float = 15.0,
) -> ThreeLiveReport:
    """Validate a Three.js snippet inside `three-live-cli`'s sandboxed Boa VM."""
    bin_path = resolve_three_live_bin(cli_path)
    if bin_path is None:
        return ThreeLiveReport(available=False, ok=True, raw_output="three-live-cli not installed")
    with tempfile.NamedTemporaryFile(suffix=".js", mode="w", encoding="utf-8", delete=False) as tf:
        tf.write(js_code)
        js_file = Path(tf.name)
    try:
        res = subprocess.run(
            [str(bin_path), "validate", str(js_file)],
            capture_output=True,
            text=True,
            timeout=timeout_sec,
            check=False,
        )
        combined = f"{res.stdout}\n{res.stderr}".strip()
        return _parse_validate_output(combined, res.returncode)
    except Exception as exc:
        return ThreeLiveReport(available=True, ok=False, errors=[str(exc)], raw_output=str(exc))
    finally:
        js_file.unlink(missing_ok=True)


def export_three_js_glb(
    js_code: str,
    out_glb: Path,
    *,
    cli_path: Path | None = None,
    timeout_sec: float = 20.0,
) -> bool:
    """Compile a validated Three.js script into a binary `.glb` asset."""
    bin_path = resolve_three_live_bin(cli_path)
    if bin_path is None:
        return False
    out_glb.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(suffix=".js", mode="w", encoding="utf-8", delete=False) as tf:
        tf.write(js_code)
        js_file = Path(tf.name)
    try:
        res = subprocess.run(
            [str(bin_path), "convert", str(js_file), "-o", str(out_glb)],
            capture_output=True,
            text=True,
            timeout=timeout_sec,
            check=False,
        )
        return res.returncode == 0 and out_glb.exists() and out_glb.stat().st_size > 100
    except Exception:
        return False
    finally:
        js_file.unlink(missing_ok=True)


def render_three_js_contact_sheet(
    js_code: str,
    out_png: Path,
    *,
    cli_path: Path | None = None,
    timeout_sec: float = 25.0,
) -> bool:
    """Render a zero-GPU headless orthographic quad contact sheet PNG for AI verification."""
    bin_path = resolve_three_live_bin(cli_path)
    if bin_path is None:
        return False
    out_png.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(suffix=".js", mode="w", encoding="utf-8", delete=False) as tf:
        tf.write(js_code)
        js_file = Path(tf.name)
    try:
        res = subprocess.run(
            [str(bin_path), "render", str(js_file), "-o", str(out_png)],
            capture_output=True,
            text=True,
            timeout=timeout_sec,
            check=False,
        )
        return res.returncode == 0 and out_png.exists() and out_png.stat().st_size > 1000
    except Exception:
        return False
    finally:
        js_file.unlink(missing_ok=True)


def build_props_validation_script(
    props: list[dict[str, Any]],
    accent: str = "#22D3EE",
    accent2: str = "#A78BFA",
) -> str:
    """Build a properly lit Three.js scene snippet from dynamic prop specs for `three-live-cli` linting."""
    acc_hex = accent.replace("#", "0x") if accent.startswith("#") else "0x22d3ee"
    acc2_hex = accent2.replace("#", "0x") if accent2.startswith("#") else "0xa78bfa"
    lines = [
        "const amb = new THREE.AmbientLight(0xffffff, 0.9);",
        "const key = new THREE.DirectionalLight(0xffffff, 2.2);",
        "key.position.set(4, 6, 5);",
        "scene.add(amb, key);",
        "const root = new THREE.Group();",
    ]
    geo_map = {
        "box": "new THREE.BoxGeometry(1, 1, 1)",
        "sphere": "new THREE.SphereGeometry(0.6, 20, 16)",
        "icosahedron": "new THREE.IcosahedronGeometry(0.62, 0)",
        "octahedron": "new THREE.OctahedronGeometry(0.65, 0)",
        "torus": "new THREE.TorusGeometry(0.6, 0.16, 12, 32)",
        "cylinder": "new THREE.CylinderGeometry(0.45, 0.45, 1.0, 20)",
        "cone": "new THREE.ConeGeometry(0.55, 1.0, 18)",
        "ring": "new THREE.TorusGeometry(0.8, 0.08, 10, 36)",
    }
    for idx, pr in enumerate((props or [])[:8]):
        kind = str(pr.get("kind") or "octahedron")
        geo = geo_map.get(kind, geo_map["octahedron"])
        col = str(pr.get("color") or (accent if idx % 2 == 0 else accent2))
        col_hex = col.replace("#", "0x") if col.startswith("#") else acc_hex
        pos = pr.get("pos") if isinstance(pr.get("pos"), list) and len(pr.get("pos")) == 3 else [0, 0.8, -1.5]
        scl = pr.get("scale") if isinstance(pr.get("scale"), list) and len(pr.get("scale")) == 3 else [0.45, 0.45, 0.45]
        lines.append(
            f"const m{idx} = new THREE.Mesh({geo}, new THREE.MeshStandardMaterial({{ "
            f"color: {col_hex}, emissive: {acc2_hex if idx % 2 else acc_hex}, emissiveIntensity: 0.35, "
            f"metalness: 0.45, roughness: 0.25 }}));"
        )
        lines.append(f"m{idx}.position.set({float(pos[0]):.2f}, {float(pos[1]):.2f}, {float(pos[2]):.2f});")
        lines.append(f"m{idx}.scale.set({float(scl[0]):.2f}, {float(scl[1]):.2f}, {float(scl[2]):.2f});")
        lines.append(f"root.add(m{idx});")
    lines.append("scene.add(root);")
    return "\n".join(lines) + "\n"
