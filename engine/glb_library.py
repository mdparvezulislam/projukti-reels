"""Procedural GLB 3D Asset Library powered by Google `three-live-cli`.

Builds, spatially validates (`TL100-TL606`), and caches reusable binary `.glb`
hero models under `assets/models_3d/` so Three.js `GLTFLoader` can render crisp
multi-part 3D products/props with zero external paid APIs or Blender dependency.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from core.config import settings
from engine.three_live_bridge import (
    export_three_js_glb,
    three_live_available,
    validate_three_js_scene,
)

MODELS_DIR = settings.assets_dir / "models_3d"
MANIFEST_PATH = MODELS_DIR / "manifest.json"

# Clean, properly lit, grounded Three.js scripts compiled into binary .glb via Boa sandbox
GLB_SPECS: dict[str, dict[str, Any]] = {
    "ai_neural_core": {
        "world": "ai_tech",
        "title": "AI Neural Core",
        "keywords": ["ai", "llm", "gemini", "claude", "neural", "brain", "এআই", "জেমিনি", "মডেল", "স্কিল"],
        "js": """
const amb = new THREE.AmbientLight(0xffffff, 0.85);
const key = new THREE.DirectionalLight(0xffffff, 2.2);
key.position.set(4, 6, 5);
scene.add(amb, key);
const root = new THREE.Group();
const core = new THREE.Mesh(
  new THREE.IcosahedronGeometry(0.84, 1),
  new THREE.MeshStandardMaterial({ color: 0x22d3ee, emissive: 0x0ea5e9, emissiveIntensity: 0.45, metalness: 0.68, roughness: 0.16 })
);
core.position.set(0, 1.78, 0);
const inner = new THREE.Mesh(
  new THREE.OctahedronGeometry(1.06, 0),
  new THREE.MeshStandardMaterial({ color: 0x6366f1, metalness: 0.82, roughness: 0.22 })
);
inner.position.set(0, 1.78, 0);
inner.scale.set(0.72, 0.72, 0.72);
const r1 = new THREE.Mesh(
  new THREE.TorusGeometry(1.28, 0.06, 16, 48),
  new THREE.MeshStandardMaterial({ color: 0x38bdf8, emissive: 0x0284c7, emissiveIntensity: 0.35, metalness: 0.85, roughness: 0.15 })
);
r1.position.set(0, 1.78, 0);
r1.rotation.set(0.65, 0.3, 0.2);
const r2 = new THREE.Mesh(
  new THREE.TorusGeometry(1.42, 0.048, 16, 48),
  new THREE.MeshStandardMaterial({ color: 0xa78bfa, emissive: 0x7c3aed, emissiveIntensity: 0.32, metalness: 0.85, roughness: 0.18 })
);
r2.position.set(0, 1.78, 0);
r2.rotation.set(-0.55, 0.85, -0.35);
const satA = new THREE.Mesh(new THREE.SphereGeometry(0.16, 16, 12), new THREE.MeshStandardMaterial({ color: 0xfacc15, emissive: 0xf59e0b, emissiveIntensity: 0.55, metalness: 0.3, roughness: 0.18 }));
satA.position.set(1.24, 2.22, 0.32);
const satB = new THREE.Mesh(new THREE.SphereGeometry(0.14, 16, 12), new THREE.MeshStandardMaterial({ color: 0x2dd4bf, emissive: 0x0d9488, emissiveIntensity: 0.5, metalness: 0.3, roughness: 0.2 }));
satB.position.set(-1.18, 1.32, 0.38);
const base = new THREE.Mesh(new THREE.CylinderGeometry(0.88, 1.04, 0.22, 32), new THREE.MeshStandardMaterial({ color: 0x475569, metalness: 0.72, roughness: 0.28 }));
base.position.set(0, 0.11, 0);
const stem = new THREE.Mesh(new THREE.CylinderGeometry(0.11, 0.16, 0.88, 20), new THREE.MeshStandardMaterial({ color: 0x64748b, metalness: 0.78, roughness: 0.22 }));
stem.position.set(0, 0.62, 0);
root.add(base, stem, core, inner, r1, r2, satA, satB);
scene.add(root);
""",
    },
    "cyber_shield": {
        "world": "cyber_security",
        "title": "Cyber Defense Shield",
        "keywords": ["cyber", "security", "hack", "shield", "scam", "সাইবার", "হ্যাক", "নিরাপত্তা", "সুরক্ষা", "পাসওয়ার্ড"],
        "js": """
const amb = new THREE.AmbientLight(0xffffff, 0.85);
const key = new THREE.DirectionalLight(0xffffff, 2.2);
key.position.set(4, 6, 5);
scene.add(amb, key);
const root = new THREE.Group();
const outer = new THREE.Mesh(
  new THREE.CylinderGeometry(1.38, 0.78, 0.34, 6),
  new THREE.MeshStandardMaterial({ color: 0x18181b, metalness: 0.84, roughness: 0.22 })
);
outer.rotation.x = Math.PI / 2;
outer.scale.set(1.0, 1.0, 1.25);
outer.position.set(0, 1.55, 0);
const rim = new THREE.Mesh(
  new THREE.TorusGeometry(1.22, 0.08, 12, 6),
  new THREE.MeshStandardMaterial({ color: 0xf43f5e, emissive: 0xe11d48, emissiveIntensity: 0.45, metalness: 0.65, roughness: 0.2 })
);
rim.position.set(0, 1.55, 0.14);
const lockBody = new THREE.Mesh(
  new THREE.BoxGeometry(0.76, 0.66, 0.32),
  new THREE.MeshStandardMaterial({ color: 0xfbbf24, metalness: 0.82, roughness: 0.18 })
);
lockBody.position.set(0, 1.42, 0.28);
const shackle = new THREE.Mesh(
  new THREE.TorusGeometry(0.24, 0.075, 12, 24, Math.PI),
  new THREE.MeshStandardMaterial({ color: 0xe5e7eb, metalness: 0.92, roughness: 0.14 })
);
shackle.position.set(0, 1.76, 0.28);
const base = new THREE.Mesh(new THREE.BoxGeometry(1.8, 0.2, 0.85), new THREE.MeshStandardMaterial({ color: 0x27272a, metalness: 0.75, roughness: 0.3 }));
base.position.set(0, 0.1, 0);
root.add(base, outer, rim, lockBody, shackle);
scene.add(root);
""",
    },
    "chip_processor": {
        "world": "coding_diy",
        "title": "Silicon AI Chip",
        "keywords": ["chip", "gpu", "cpu", "hardware", "code", "processor", "চিপ", "কোডিং", "হার্ডওয়্যার", "প্রসেসর"],
        "js": """
const amb = new THREE.AmbientLight(0xffffff, 0.85);
const key = new THREE.DirectionalLight(0xffffff, 2.2);
key.position.set(4, 6, 5);
scene.add(amb, key);
const root = new THREE.Group();
const pcb = new THREE.Mesh(
  new THREE.BoxGeometry(2.3, 0.24, 2.3),
  new THREE.MeshStandardMaterial({ color: 0x0f766e, metalness: 0.32, roughness: 0.38 })
);
pcb.position.set(0, 0.65, 0);
const die = new THREE.Mesh(
  new THREE.BoxGeometry(1.32, 0.28, 1.32),
  new THREE.MeshStandardMaterial({ color: 0x1e293b, metalness: 0.88, roughness: 0.16 })
);
die.position.set(0, 0.91, 0);
const coreGlow = new THREE.Mesh(
  new THREE.BoxGeometry(0.68, 0.12, 0.68),
  new THREE.MeshStandardMaterial({ color: 0x22d3ee, emissive: 0x06b6d4, emissiveIntensity: 0.65, metalness: 0.4, roughness: 0.12 })
);
coreGlow.position.set(0, 1.11, 0);
for (let i = -3; i <= 3; i++) {
  const pinZ1 = new THREE.Mesh(new THREE.BoxGeometry(0.11, 0.12, 0.28), new THREE.MeshStandardMaterial({ color: 0xfbbf24, metalness: 0.92, roughness: 0.18 }));
  pinZ1.position.set(i * 0.28, 0.65, 1.24);
  const pinZ2 = pinZ1.clone();
  pinZ2.position.z = -1.24;
  const pinX1 = new THREE.Mesh(new THREE.BoxGeometry(0.28, 0.12, 0.11), new THREE.MeshStandardMaterial({ color: 0xfbbf24, metalness: 0.92, roughness: 0.18 }));
  pinX1.position.set(1.24, 0.65, i * 0.28);
  const pinX2 = pinX1.clone();
  pinX2.position.x = -1.24;
  root.add(pinZ1, pinZ2, pinX1, pinX2);
}
root.rotation.set(0.42, 0.55, 0);
root.position.set(0, 0.65, 0);
root.add(pcb, die, coreGlow);
scene.add(root);
""",
    },
    "space_telescope": {
        "world": "science_space",
        "title": "Orbital Mirror Array",
        "keywords": ["space", "nasa", "webb", "telescope", "galaxy", "নাসা", "মহাকাশ", "টেলিস্কোপ", "তারা", "বিজ্ঞান"],
        "js": """
const amb = new THREE.AmbientLight(0xffffff, 0.85);
const key = new THREE.DirectionalLight(0xffffff, 2.3);
key.position.set(5, 6, 4);
scene.add(amb, key);
const root = new THREE.Group();
const gold = new THREE.MeshStandardMaterial({ color: 0xfbbf24, metalness: 0.92, roughness: 0.14 });
const hexOffsets = [[0, 0], [0.58, 0], [-0.58, 0], [0.29, 0.5], [-0.29, 0.5], [0.29, -0.5], [-0.29, -0.5]];
for (let i = 0; i < hexOffsets.length; i++) {
  const seg = new THREE.Mesh(new THREE.CylinderGeometry(0.28, 0.28, 0.12, 6), gold);
  seg.rotation.x = Math.PI / 2;
  seg.position.set(hexOffsets[i][0], 1.55 + hexOffsets[i][1], 0.1);
  root.add(seg);
}
const sunshield = new THREE.Mesh(new THREE.BoxGeometry(2.4, 0.14, 1.35), new THREE.MeshStandardMaterial({ color: 0xcbd5e1, metalness: 0.72, roughness: 0.26 }));
sunshield.position.set(0, 0.68, 0.0);
const boom = new THREE.Mesh(new THREE.CylinderGeometry(0.05, 0.05, 1.25, 12), new THREE.MeshStandardMaterial({ color: 0x334155, metalness: 0.8, roughness: 0.3 }));
boom.rotation.x = Math.PI / 2;
boom.position.set(0, 1.55, 0.72);
const sensor = new THREE.Mesh(new THREE.BoxGeometry(0.28, 0.28, 0.22), new THREE.MeshStandardMaterial({ color: 0x60a5fa, emissive: 0x2563eb, emissiveIntensity: 0.45, metalness: 0.7, roughness: 0.2 }));
sensor.position.set(0, 1.55, 1.36);
root.add(sunshield, boom, sensor);
scene.add(root);
""",
    },
    "globe_network": {
        "world": "geo_map_whatif",
        "title": "Connected Globe Network",
        "keywords": ["world", "global", "map", "network", "earth", "internet", "বিশ্ব", "গ্লোবাল", "মানচিত্র", "নেটওয়ার্ক"],
        "js": """
const amb = new THREE.AmbientLight(0xffffff, 0.85);
const key = new THREE.DirectionalLight(0xffffff, 2.2);
key.position.set(4, 6, 5);
scene.add(amb, key);
const root = new THREE.Group();
const globe = new THREE.Mesh(
  new THREE.SphereGeometry(1.12, 28, 22),
  new THREE.MeshStandardMaterial({ color: 0x0284c7, metalness: 0.38, roughness: 0.28 })
);
globe.position.set(0, 1.48, 0);
const ring1 = new THREE.Mesh(
  new THREE.TorusGeometry(1.42, 0.048, 12, 48),
  new THREE.MeshStandardMaterial({ color: 0xfacc15, emissive: 0xeab308, emissiveIntensity: 0.4, metalness: 0.75, roughness: 0.18 })
);
ring1.position.set(0, 1.48, 0);
ring1.rotation.set(1.1, 0.35, 0.2);
const ring2 = new THREE.Mesh(
  new THREE.TorusGeometry(1.56, 0.038, 12, 48),
  new THREE.MeshStandardMaterial({ color: 0x38bdf8, metalness: 0.8, roughness: 0.2 })
);
ring2.position.set(0, 1.48, 0);
ring2.rotation.set(0.35, -0.75, 0.45);
const stand = new THREE.Mesh(new THREE.CylinderGeometry(0.14, 0.22, 0.52, 18), new THREE.MeshStandardMaterial({ color: 0x334155, metalness: 0.85, roughness: 0.25 }));
stand.position.set(0, 0.38, 0);
const base = new THREE.Mesh(new THREE.CylinderGeometry(0.75, 0.88, 0.18, 24), new THREE.MeshStandardMaterial({ color: 0x0f172a, metalness: 0.8, roughness: 0.28 }));
base.position.set(0, 0.09, 0);
root.add(base, stand, globe, ring1, ring2);
scene.add(root);
""",
    },
    "rocket_launch": {
        "world": "science_space",
        "title": "Launch Rocket",
        "keywords": ["launch", "speed", "fast", "growth", "boost", "rocket", "রকেট", "দ্রুত", "লঞ্চ", "গতি"],
        "js": """
const amb = new THREE.AmbientLight(0xffffff, 0.85);
const key = new THREE.DirectionalLight(0xffffff, 2.2);
key.position.set(4, 6, 5);
scene.add(amb, key);
const root = new THREE.Group();
const body = new THREE.Mesh(new THREE.CylinderGeometry(0.42, 0.50, 1.55, 24), new THREE.MeshStandardMaterial({ color: 0xf8fafc, metalness: 0.38, roughness: 0.24 }));
body.position.set(0, 1.15, 0);
const nose = new THREE.Mesh(new THREE.ConeGeometry(0.42, 0.72, 24), new THREE.MeshStandardMaterial({ color: 0xe11d48, metalness: 0.42, roughness: 0.24 }));
nose.position.set(0, 2.28, 0);
const win = new THREE.Mesh(new THREE.SphereGeometry(0.17, 16, 12), new THREE.MeshStandardMaterial({ color: 0x38bdf8, emissive: 0x0284c7, emissiveIntensity: 0.45, metalness: 0.65, roughness: 0.14 }));
win.position.set(0, 1.42, 0.40);
for (let i = 0; i < 3; i++) {
  const a = (i * Math.PI * 2) / 3;
  const fin = new THREE.Mesh(new THREE.BoxGeometry(0.12, 0.58, 0.48), new THREE.MeshStandardMaterial({ color: 0xe11d48, metalness: 0.45, roughness: 0.28 }));
  fin.position.set(Math.sin(a) * 0.50, 0.58, Math.cos(a) * 0.50);
  fin.rotation.y = a;
  root.add(fin);
}
const plume = new THREE.Mesh(new THREE.ConeGeometry(0.28, 0.44, 18), new THREE.MeshStandardMaterial({ color: 0xf59e0b, emissive: 0xf97316, emissiveIntensity: 0.85, metalness: 0.1, roughness: 0.2 }));
plume.rotation.x = Math.PI;
plume.position.set(0, 0.22, 0);
root.add(body, nose, win, plume);
scene.add(root);
""",
    },
    "trophy_crest": {
        "world": "sports_viral",
        "title": "Champion Trophy",
        "keywords": ["win", "top", "best", "champion", "record", "trophy", "সেরা", "রেকর্ড", "জয়", "চ্যাম্পিয়ন"],
        "js": """
const amb = new THREE.AmbientLight(0xffffff, 0.85);
const key = new THREE.DirectionalLight(0xffffff, 2.3);
key.position.set(4, 6, 5);
scene.add(amb, key);
const root = new THREE.Group();
const gold = new THREE.MeshStandardMaterial({ color: 0xfacc15, metalness: 0.92, roughness: 0.16 });
const cup = new THREE.Mesh(new THREE.CylinderGeometry(0.76, 0.36, 1.05, 28), gold);
cup.position.set(0, 1.48, 0);
const rim = new THREE.Mesh(new THREE.TorusGeometry(0.76, 0.065, 12, 32), gold);
rim.rotation.x = Math.PI / 2;
rim.position.set(0, 2.0, 0);
const hL = new THREE.Mesh(new THREE.TorusGeometry(0.28, 0.055, 10, 24), gold);
hL.position.set(-0.68, 1.56, 0);
const hR = hL.clone();
hR.position.x = 0.68;
const stem = new THREE.Mesh(new THREE.CylinderGeometry(0.14, 0.24, 0.54, 20), gold);
stem.position.set(0, 0.72, 0);
const plinth = new THREE.Mesh(new THREE.BoxGeometry(1.12, 0.44, 1.12), new THREE.MeshStandardMaterial({ color: 0x64748b, metalness: 0.55, roughness: 0.3 }));
plinth.position.set(0, 0.22, 0);
root.add(plinth, stem, cup, rim, hL, hR);
scene.add(root);
""",
    },
    "vault_lock": {
        "world": "protocol_discipline",
        "title": "Unlocked Smart Vault",
        "keywords": ["free", "unlock", "vault", "open", "paid", "price", "ফ্রি", "আনলক", "লক", "দাম", "বিনামূল্যে"],
        "js": """
const amb = new THREE.AmbientLight(0xffffff, 0.85);
const key = new THREE.DirectionalLight(0xffffff, 2.2);
key.position.set(4, 6, 5);
scene.add(amb, key);
const root = new THREE.Group();
const body = new THREE.Mesh(new THREE.BoxGeometry(1.92, 1.92, 1.18), new THREE.MeshStandardMaterial({ color: 0x1e293b, metalness: 0.84, roughness: 0.22 }));
body.position.set(0, 1.06, 0);
const door = new THREE.Mesh(new THREE.BoxGeometry(1.66, 1.66, 0.16), new THREE.MeshStandardMaterial({ color: 0x334155, metalness: 0.86, roughness: 0.18 }));
door.position.set(-0.22, 1.06, 0.72);
door.rotation.y = -0.58;
const wheel = new THREE.Mesh(new THREE.TorusGeometry(0.36, 0.065, 12, 24), new THREE.MeshStandardMaterial({ color: 0xf59e0b, metalness: 0.9, roughness: 0.16 }));
wheel.position.set(-0.26, 1.06, 0.86);
wheel.rotation.y = -0.58;
const gem = new THREE.Mesh(new THREE.OctahedronGeometry(0.46, 0), new THREE.MeshStandardMaterial({ color: 0x10b981, emissive: 0x059669, emissiveIntensity: 0.7, metalness: 0.35, roughness: 0.12 }));
gem.position.set(0.18, 1.08, 0.42);
const base = new THREE.Mesh(new THREE.BoxGeometry(2.15, 0.14, 1.38), new THREE.MeshStandardMaterial({ color: 0x0f172a, metalness: 0.8, roughness: 0.3 }));
base.position.set(0, 0.07, 0);
root.add(base, body, door, wheel, gem);
scene.add(root);
""",
    },
}


def build_glb_library(
    out_dir: Path | None = None,
    *,
    force: bool = False,
) -> dict[str, Any]:
    """Compile and validate all GLB specs via `three-live-cli` into `assets/models_3d/`."""
    target_dir = out_dir or MODELS_DIR
    target_dir.mkdir(parents=True, exist_ok=True)
    if not three_live_available():
        return {"ok": False, "reason": "three-live-cli not installed", "models": {}}

    manifest: dict[str, Any] = {"models": {}}
    for asset_id, spec in GLB_SPECS.items():
        glb_path = target_dir / f"{asset_id}.glb"
        js_code = str(spec["js"]).strip()
        rep = validate_three_js_scene(js_code)
        built = False
        if force or not glb_path.exists() or glb_path.stat().st_size < 1000:
            built = export_three_js_glb(js_code, glb_path)
        else:
            built = True
        manifest["models"][asset_id] = {
            "file": f"{asset_id}.glb",
            "world": spec["world"],
            "title": spec["title"],
            "keywords": spec["keywords"],
            "built": built and glb_path.exists(),
            "bytes": glb_path.stat().st_size if glb_path.exists() else 0,
            "valid": rep.ok,
            "meshes": rep.meshes,
            "vertices": rep.vertices,
            "warnings": rep.warnings[:4],
            "errors": rep.errors[:4],
        }
    manifest_file = target_dir / "manifest.json"
    manifest_file.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"ok": all(m["built"] for m in manifest["models"].values()), **manifest}


def list_glb_assets() -> list[str]:
    """Return IDs of built `.glb` assets available on disk."""
    return [aid for aid in GLB_SPECS if (MODELS_DIR / f"{aid}.glb").exists()]


def resolve_glb_asset_path(asset_id: str) -> Path | None:
    """Safely resolve a known GLB asset ID to its local path (no path traversal)."""
    key = str(asset_id or "").strip().lower().removesuffix(".glb")
    if key not in GLB_SPECS:
        return None
    p = (MODELS_DIR / f"{key}.glb").resolve()
    if not str(p).startswith(str(MODELS_DIR.resolve())) or not p.exists():
        return None
    return p


def match_glb_asset_for_scene(text: str, world_key: str) -> str:
    """Pick the best matching built GLB asset ID for a scene narration/headline."""
    low = str(text or "").lower()
    available = set(list_glb_assets())
    if not available:
        return ""
    for asset_id, spec in GLB_SPECS.items():
        if asset_id not in available:
            continue
        if any(str(k).lower() in low for k in spec["keywords"]):
            return asset_id
    for asset_id, spec in GLB_SPECS.items():
        if asset_id in available and spec["world"] == world_key:
            return asset_id
    return next(iter(sorted(available)), "")
