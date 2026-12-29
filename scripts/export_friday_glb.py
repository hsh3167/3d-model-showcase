#!/usr/bin/env python3
"""
Extract FRIDAY (hsh3167/holiday) procedural 3D meshes into colored PBR .glb files.

Usage:
  python3 scripts/export_friday_glb.py --scope full --out models/github/gh-friday-rev-l.glb
  python3 scripts/export_friday_glb.py --scope hand --out models/github/gh-friday-hand.glb
"""
import argparse
import json
import re
import shutil
import subprocess
import tempfile
from collections import defaultdict
from pathlib import Path

import numpy as np
import trimesh

NODE_EXTRACTOR = r"""
const fs = require('node:fs');
const vm = require('node:vm');
const path = require('node:path');
const { performance } = require('node:perf_hooks');

const [repoDir, scope, outJson] = process.argv.slice(2);
const gl = new Proxy(
  {
    createShader: () => ({}),
    createProgram: () => ({}),
    createVertexArray: () => ({}),
    createBuffer: () => ({}),
    getShaderParameter: () => true,
    getProgramParameter: () => true,
    getAttribLocation: () => 0,
    getUniformLocation: () => ({}),
    bufferData: () => {},
  },
  { get: (o, k) => (k in o ? o[k] : k === k.toUpperCase() ? 1 : () => {}) }
);
const noop = () => {};
const gradient = { addColorStop: noop };
const ctx = new Proxy(
  { createRadialGradient: () => gradient },
  { get: (o, k) => (k in o ? o[k] : noop), set: (o, k, v) => ((o[k] = v), true) }
);
const elements = new Map();
const raf = [];
function element(id = '') {
  const el = {
    id,
    value: { mass: 135, slope: 3, accel: 0.4 }[id] || 0,
    min: 0,
    max: 1000,
    checked: true,
    clientWidth: 960,
    clientHeight: 500,
    width: 0,
    height: 0,
    textContent: '',
    style: {},
    dataset: {},
    classList: { add: noop, remove: noop, toggle: noop },
    addEventListener: noop,
    dispatchEvent: noop,
    setAttribute: noop,
    append: noop,
    before: noop,
    setPointerCapture: noop,
    getBoundingClientRect: () => ({ left: 0, top: 0 }),
    getContext: (type) => (type === '2d' ? ctx : gl),
  };
  el.querySelector = () => element();
  el.parentElement = { append: noop };
  return el;
}
const document = {
  addEventListener: noop,
  getElementById: (id) => {
    if (!elements.has(id)) elements.set(id, element(id));
    return elements.get(id);
  },
  querySelectorAll: () => [],
  createElement: () => element(),
};
const c = {
  console,
  Math,
  performance,
  document,
  localStorage: { getItem: () => null, setItem: noop },
  ResizeObserver: class { observe() {} },
  IntersectionObserver: class { observe() {} },
  requestAnimationFrame: (f) => raf.push(f),
  setTimeout: () => 1,
  clearTimeout: noop,
  Event: class {},
  URL: {},
  Blob: class {},
};
c.window = c;
c.devicePixelRatio = 1;
vm.createContext(c);
const run = (code) => vm.runInContext(code, c);
const json = (code) => JSON.parse(run('JSON.stringify(' + code + ')'));

const modules = [
  'mechanism', 'belt-design', 'belt-geometry', 'hand-design',
  'upper-body', 'hand-geometry', 'arm-analysis', 'battery-design',
  'camera-design', 'camera-geometry', 'ride-design', 'ride-geometry',
  'gpu-viewer', 'app'
];
for (const mod of modules) {
  const filePath = path.join(repoDir, 'dist', mod + '.js');
  if (fs.existsSync(filePath)) {
    run(fs.readFileSync(filePath, 'utf8'));
  }
}
function flush() { while (raf.length) raf.shift()(); }
flush();
run(`mechanism.scope='${scope}'; mechanism.covers=false; draw();`);
flush();
const faces = json('faces');
fs.writeFileSync(outJson, JSON.stringify(faces));
console.log(`Extracted FRIDAY scope='${scope}': ${faces.length} faces`);
"""


def parse_rgba(color_str, alpha):
    nums = [float(x) for x in re.findall(r"[\d.]+", str(color_str))]
    r, g, b = (nums[0], nums[1], nums[2]) if len(nums) >= 3 else (180, 190, 200)
    a = max(0.0, min(1.0, float(alpha if alpha is not None else 1.0)))
    return (int(round(r)), int(round(g)), int(round(b)), int(round(a * 255)))


def faces_to_glb(faces, out_glb: Path):
    groups = defaultdict(lambda: {"verts": [], "tris": []})
    for f in faces:
        pts = f.get("verts") or []
        if len(pts) < 3:
            continue
        rgba = parse_rgba(f.get("color", "rgb(180,190,200)"), f.get("alpha", 1.0))
        if rgba[3] < 20:
            continue
        pid = str(f.get("id") or "part")
        g = groups[(pid, rgba)]
        base_idx = len(g["verts"])
        # Convert mm -> m and +Z up -> glTF +Y up
        for p in pts:
            g["verts"].append([p[0] / 1000.0, p[2] / 1000.0, -p[1] / 1000.0])
        for i in range(1, len(pts) - 1):
            g["tris"].append([base_idx, base_idx + i, base_idx + i + 1])

    scene = trimesh.Scene()
    for idx, ((pid, rgba), data) in enumerate(groups.items()):
        if not data["tris"]:
            continue
        mesh = trimesh.Trimesh(
            vertices=np.array(data["verts"], dtype=np.float64),
            faces=np.array(data["tris"], dtype=np.int64),
            process=False,
        )
        r, g, b, a = rgba
        is_glass = a < 240
        mat = trimesh.visual.material.PBRMaterial(
            name=f"{pid}_{idx}",
            baseColorFactor=[r / 255.0, g / 255.0, b / 255.0, a / 255.0],
            metallicFactor=0.15 if is_glass else 0.42,
            roughnessFactor=0.18 if is_glass else 0.42,
            doubleSided=True,
            alphaMode="BLEND" if is_glass else "OPAQUE",
        )
        mesh.visual = trimesh.visual.TextureVisuals(material=mat)
        scene.add_geometry(mesh, node_name=f"{pid}_{idx}", geom_name=f"{pid}_{idx}")

    out_glb.parent.mkdir(parents=True, exist_ok=True)
    scene.export(str(out_glb))


def export_friday_scope(owner: str, repo: str, scope: str, out_glb: Path, repo_dir: Path | None = None):
    tmp = Path(tempfile.mkdtemp(prefix="friday_export_"))
    try:
        if repo_dir is None:
            repo_dir = tmp / "holiday"
            subprocess.run(
                ["git", "clone", "--depth", "1", f"https://github.com/{owner}/{repo}.git", str(repo_dir)],
                check=True,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
            )
        extractor_js = tmp / "extract.cjs"
        extractor_js.write_text(NODE_EXTRACTOR, encoding="utf-8")
        faces_json = tmp / f"faces_{scope}.json"
        subprocess.run(
            ["node", str(extractor_js), str(repo_dir), scope, str(faces_json)],
            check=True,
        )
        faces = json.loads(faces_json.read_text(encoding="utf-8"))
        faces_to_glb(faces, out_glb)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def main():
    parser = argparse.ArgumentParser(description="Export FRIDAY procedural JS 3D geometry to GLB")
    parser.add_argument("--owner", default="hsh3167")
    parser.add_argument("--repo", default="holiday")
    parser.add_argument("--scope", choices=["full", "hand", "base", "waist", "upper"], required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--repo-dir", default="", help="Optional already-cloned holiday repo directory")
    args = parser.parse_args()

    export_friday_scope(
        args.owner,
        args.repo,
        args.scope,
        Path(args.out),
        Path(args.repo_dir) if args.repo_dir else None,
    )


if __name__ == "__main__":
    main()
