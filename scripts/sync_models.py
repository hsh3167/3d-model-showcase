#!/usr/bin/env python3
"""
GitHub & Google Drive 3D Model Sync & Conversion Pipeline.

Usage:
  python3 scripts/sync_models.py                             # Build/update all missing models & data/models.json
  python3 scripts/sync_models.py --github-only --changed-only # CI mode: rebuild only GitHub repos with new commits
  python3 scripts/sync_models.py --github-only --check-changes # Fast check whether any watched GitHub repo changed
  python3 scripts/sync_models.py --only id1 id2              # Process specific model IDs
  python3 scripts/sync_models.py --force                     # Force re-convert existing GLBs/thumbnails
  python3 scripts/sync_models.py --discover                  # Scan GitHub & Google Drive for new 3D files
"""
import argparse
import base64
import datetime
import json
import os
import shutil
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SOURCES_PATH = ROOT / "scripts" / "sources.json"
BLENDER_SCRIPT = ROOT / "scripts" / "blender_export_and_thumb.py"
FRIDAY_EXPORTER = ROOT / "scripts" / "export_friday_glb.py"
MODELS_DIR = ROOT / "models"
THUMBS_DIR = ROOT / "assets" / "thumbnails"
DATA_OUT = ROOT / "data" / "models.json"
SYNC_STATE_OUT = ROOT / "data" / "sync-state.json"


def run(cmd, check=True, capture=False):
    return subprocess.run(
        cmd,
        check=check,
        text=True,
        stdout=subprocess.PIPE if capture else None,
        stderr=subprocess.PIPE if capture else None,
    )


def github_api_get(endpoint: str):
    """Call GitHub REST API using GITHUB_TOKEN if present, falling back to gh CLI."""
    url = f"https://api.github.com/{endpoint.lstrip('/')}"
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": "3d-model-showcase-sync",
    }
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except Exception:
        # Fallback to gh CLI when running in local/remote dev environment
        out = subprocess.check_output(["gh", "api", endpoint.lstrip("/")], text=True)
        return json.loads(out)


def fetch_github_repo_heads(owner: str, repos: list[str]) -> dict[str, dict]:
    """Return latest commit SHA and default branch for each watched GitHub repository."""
    result = {}
    for repo in sorted(set(repos)):
        info = github_api_get(f"repos/{owner}/{repo}")
        branch = info.get("default_branch") or "main"
        commit = github_api_get(f"repos/{owner}/{repo}/commits/{branch}")
        result[repo] = {
            "branch": branch,
            "sha": commit.get("sha", ""),
            "committedAt": (commit.get("commit", {}).get("committer") or {}).get("date", ""),
        }
    return result


def load_sync_state() -> dict:
    if SYNC_STATE_OUT.exists():
        try:
            return json.loads(SYNC_STATE_OUT.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {"repos": {}}


def save_sync_state(repo_heads: dict[str, dict]):
    SYNC_STATE_OUT.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "updatedAt": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "repos": repo_heads,
    }
    SYNC_STATE_OUT.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def download_github_file(owner: str, repo: str, path: str, dest: Path, branch: str = "main"):
    """Download a file from GitHub (prefers raw.githubusercontent.com / GitHub Pages, falls back to API)."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    urls = [
        f"https://raw.githubusercontent.com/{owner}/{repo}/{branch}/{path}",
        f"https://{owner}.github.io/{repo}/{path}",
    ]
    for url in urls:
        res = subprocess.run(
            ["curl", "-fsSL", "--max-time", "120", "-o", str(dest), url],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        if res.returncode == 0 and dest.exists() and dest.stat().st_size > 0:
            return
    info = github_api_get(f"repos/{owner}/{repo}/contents/{path}?ref={branch}")
    if "content" in info and info["content"]:
        dest.write_bytes(base64.b64decode(info["content"]))
    elif "sha" in info:
        blob = github_api_get(f"repos/{owner}/{repo}/git/blobs/{info['sha']}")
        dest.write_bytes(base64.b64decode(blob["content"]))
    else:
        raise RuntimeError(f"Could not download {owner}/{repo}/{path}")


def download_drive_file(drive_id: str, dest: Path):
    import time

    dest.parent.mkdir(parents=True, exist_ok=True)
    for attempt in range(3):
        res = subprocess.run(
            ["gdrive", "readonly", "download", drive_id, "--out", str(dest)],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
        )
        if res.returncode == 0 and dest.exists() and dest.stat().st_size > 0:
            time.sleep(1.5)
            return
        if "RATE_LIMIT" in res.stdout or "rateLimitExceeded" in res.stdout:
            wait_s = 12 * (attempt + 1)
            print(f"  -> Drive rate-limited; waiting {wait_s}s before retry...")
            time.sleep(wait_s)
        else:
            raise RuntimeError(res.stdout.strip()[-400:])
    raise RuntimeError(f"Drive download failed after retries for {drive_id}")


def convert_step_to_glb(step_path: Path, glb_path: Path):
    import trimesh

    glb_path.parent.mkdir(parents=True, exist_ok=True)
    file_mb = step_path.stat().st_size / (1024 * 1024)
    tol_lin = 0.8 if file_mb > 6 else 0.45
    tol_ang = 0.45 if file_mb > 6 else 0.3
    scene = trimesh.load(str(step_path), tol_linear=tol_lin, tol_angular=tol_ang)
    scene.export(str(glb_path))


def run_blender_helper(
    mode: str,
    inp: Path,
    out_thumb: Path,
    out_meta: Path,
    out_glb: Path | None = None,
    apply_cad_mat: bool = False,
):
    cmd = [
        "blender",
        "--background",
        "--python",
        str(BLENDER_SCRIPT),
        "--",
        "--mode",
        mode,
        "--input",
        str(inp),
        "--out-thumb",
        str(out_thumb),
        "--out-meta",
        str(out_meta),
        "--samples",
        "26",
    ]
    if out_glb:
        cmd += ["--out-glb", str(out_glb)]
    if apply_cad_mat:
        cmd += ["--apply-cad-mat"]
    clean_env = {
        k: v
        for k, v in os.environ.items()
        if not k.startswith(("PYTHON", "PYENV", "VIRTUAL_ENV"))
    }
    clean_env["PATH"] = "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"
    res = subprocess.run(
        cmd,
        env=clean_env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    if res.returncode != 0 or not out_meta.exists():
        print(f"  [ERROR] Blender failed for {inp.name}:\n{res.stdout[-1200:]}")
        raise RuntimeError(f"Blender failed on {inp}")


def discover_new_models():
    """Scan GitHub repositories and Google Drive for 3D files not yet in sources.json."""
    cfg = json.loads(SOURCES_PATH.read_text(encoding="utf-8"))
    owner = cfg["owner"]
    known_drive = {m.get("driveId") for m in cfg["models"] if m.get("driveId")}
    known_gh = {
        (m.get("repo"), m.get("repoPath")) for m in cfg["models"] if m.get("repo")
    }

    print("=== Scanning Google Drive for .blend / .glb / .step / .stp ===")
    for ext in [".blend", ".glb", ".gltf", ".step", ".stp"]:
        raw = subprocess.check_output(
            ["gdrive", "readonly", "search", "--name-contains", ext, "--json"], text=True
        )
        data = json.loads(raw) if raw.strip() else []
        items = data.get("files", data.get("items", [])) if isinstance(data, dict) else data
        new_items = [
            i
            for i in items
            if i.get("name", "").lower().endswith(ext) and i.get("id") not in known_drive
        ]
        if new_items:
            print(f"  New Drive {ext} ({len(new_items)}):")
            for i in new_items[:15]:
                print(f"    - {i['name']} (id={i['id']})")

    print("\n=== Scanning GitHub repositories for .glb / .gltf / .step ===")
    repos = json.loads(
        subprocess.check_output(
            ["gh", "repo", "list", owner, "--limit", "50", "--json", "name,defaultBranchRef"],
            text=True,
        )
    )
    for r in repos:
        rname = r["name"]
        if rname == "3d-model-showcase":
            continue
        br = (r.get("defaultBranchRef") or {}).get("name") or "main"
        try:
            tree = json.loads(
                subprocess.check_output(
                    ["gh", "api", f"repos/{owner}/{rname}/git/trees/{br}?recursive=1"],
                    text=True,
                    stderr=subprocess.DEVNULL,
                )
            )
        except Exception:
            continue
        for node in tree.get("tree", []):
            p = node.get("path", "")
            if node.get("type") == "blob" and p.lower().endswith((".glb", ".gltf", ".step")):
                if (rname, p) not in known_gh:
                    print(f"    - {rname}/{p}")


def check_github_changes():
    """Fast CI check: determine which watched GitHub repos changed since data/sync-state.json."""
    cfg = json.loads(SOURCES_PATH.read_text(encoding="utf-8"))
    owner = cfg["owner"]
    gh_repos = sorted({m["repo"] for m in cfg["models"] if m.get("source") == "github" and m.get("repo")})
    prev_repos = load_sync_state().get("repos", {})
    live_heads = fetch_github_repo_heads(owner, gh_repos)

    changed = []
    for r in gh_repos:
        old_sha = (prev_repos.get(r) or {}).get("sha", "")
        new_sha = live_heads[r]["sha"]
        if old_sha != new_sha:
            changed.append(r)
            print(f"CHANGED {r}: {old_sha[:7] or '(none)'} -> {new_sha[:7]}")
        else:
            print(f"UP-TO-DATE {r}: {new_sha[:7]}")

    needs_sync = len(changed) > 0
    gh_output = os.environ.get("GITHUB_OUTPUT")
    if gh_output:
        with open(gh_output, "a", encoding="utf-8") as f:
            f.write(f"needs_sync={'true' if needs_sync else 'false'}\n")
            f.write(f"changed_repos={','.join(changed)}\n")
    print(f"needs_sync={'true' if needs_sync else 'false'} changed_repos={','.join(changed)}")
    return changed, live_heads


def process_all(only_ids=None, force=False, github_only=False, changed_only=False, init_state_only=False):
    cfg = json.loads(SOURCES_PATH.read_text(encoding="utf-8"))
    owner = cfg["owner"]

    gh_repos = sorted({m["repo"] for m in cfg["models"] if m.get("source") == "github" and m.get("repo")})
    repo_heads = {}
    changed_repos = set(gh_repos)

    if github_only or changed_only or init_state_only:
        repo_heads = fetch_github_repo_heads(owner, gh_repos)
        if init_state_only:
            save_sync_state(repo_heads)
            print(f"Initialized {SYNC_STATE_OUT} for {len(repo_heads)} GitHub repos.")
            return
        if changed_only and not force:
            prev_repos = load_sync_state().get("repos", {})
            changed_repos = {
                r for r in gh_repos if (prev_repos.get(r) or {}).get("sha") != repo_heads[r]["sha"]
            }
            if not changed_repos:
                print("All watched GitHub repositories are already up to date. Nothing to rebuild.")
                return
            print(f"Rebuilding models for changed repos: {sorted(changed_repos)}")

    existing_map = {}
    if DATA_OUT.exists():
        try:
            prev = json.loads(DATA_OUT.read_text(encoding="utf-8"))
            existing_map = {m["id"]: m for m in prev.get("models", [])}
        except Exception:
            pass

    MODELS_DIR.mkdir(parents=True, exist_ok=True)
    THUMBS_DIR.mkdir(parents=True, exist_ok=True)
    DATA_OUT.parent.mkdir(parents=True, exist_ok=True)

    catalog_models = []
    tmp_dir = Path(tempfile.mkdtemp(prefix="showcase_sync_"))
    cloned_repos: dict[str, Path] = {}
    failed_repos: set[str] = set()

    try:
        for spec in cfg["models"]:
            mid = spec["id"]
            src = spec["source"]
            repo = spec.get("repo")

            # Preserve untouched models cleanly
            skip = False
            if only_ids and mid not in only_ids:
                skip = True
            elif github_only and src != "github":
                skip = True
            elif changed_only and not force and src == "github" and repo not in changed_repos:
                skip = True

            if skip:
                if mid in existing_map:
                    catalog_models.append(existing_map[mid])
                continue

            # If this repo actually changed in CI, force-refresh its GLB/thumbnail/stats
            effective_force = force or (changed_only and src == "github" and repo in changed_repos)

            print(f"\n[{mid}] {spec['title']} ({src} / {spec['format']})")
            thumb_rel = f"assets/thumbnails/{mid}.jpg"
            thumb_path = ROOT / thumb_rel
            meta_path = tmp_dir / f"{mid}.meta.json"
            convert_from = spec.get("convertFrom")

            try:
                if src == "gdrive":
                    out_glb_rel = f"models/drive/{mid}.glb"
                    out_glb = ROOT / out_glb_rel
                    if not effective_force and out_glb.exists() and thumb_path.exists() and mid in existing_map:
                        print("  -> Already built (use --force to rebuild)")
                        entry = {**existing_map[mid], **spec, "modelUrl": out_glb_rel, "thumbnail": thumb_rel}
                        catalog_models.append(entry)
                        continue

                    dl_path = tmp_dir / spec["driveFileName"]
                    print(f"  -> Downloading from Drive ({spec['driveFileName']})...")
                    download_drive_file(spec["driveId"], dl_path)

                    if convert_from == "blend":
                        print("  -> Converting .blend -> .glb + rendering studio thumbnail...")
                        run_blender_helper("blend2glb", dl_path, thumb_path, meta_path, out_glb=out_glb)
                    elif convert_from == "step":
                        print("  -> Converting .step -> .glb via OpenCASCADE/trimesh...")
                        convert_step_to_glb(dl_path, out_glb)
                        print("  -> Rendering studio thumbnail...")
                        run_blender_helper("thumb", out_glb, thumb_path, meta_path, apply_cad_mat=True)
                    else:
                        shutil.copy2(dl_path, out_glb)
                        run_blender_helper("thumb", out_glb, thumb_path, meta_path)

                    meta = json.loads(meta_path.read_text(encoding="utf-8"))
                    model_url = out_glb_rel
                    fallback_url = None

                else:
                    # GitHub source
                    repo_path = spec["repoPath"]
                    branch = (repo_heads.get(repo) or {}).get("branch") or "main"

                    if convert_from == "procedural-js":
                        out_glb_rel = f"models/github/{mid}.glb"
                        out_glb = ROOT / out_glb_rel
                        if not effective_force and out_glb.exists() and thumb_path.exists() and mid in existing_map:
                            print("  -> Already built (use --force to rebuild)")
                            entry = {**existing_map[mid], **spec, "modelUrl": out_glb_rel, "thumbnail": thumb_rel}
                            catalog_models.append(entry)
                            continue
                        if repo not in cloned_repos:
                            clone_dir = tmp_dir / f"repo_{repo}"
                            print(f"  -> Cloning {owner}/{repo} for procedural 3D extraction...")
                            subprocess.run(
                                ["git", "clone", "--depth", "1", f"https://github.com/{owner}/{repo}.git", str(clone_dir)],
                                check=True,
                                stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT,
                            )
                            cloned_repos[repo] = clone_dir
                        scope = spec.get("fridayScope") or ("hand" if "hand" in mid else "full")
                        print(f"  -> Extracting procedural JS scope='{scope}' -> {out_glb_rel}...")
                        subprocess.run(
                            [
                                sys.executable,
                                str(FRIDAY_EXPORTER),
                                "--owner",
                                owner,
                                "--repo",
                                repo,
                                "--scope",
                                scope,
                                "--out",
                                str(out_glb),
                                "--repo-dir",
                                str(cloned_repos[repo]),
                            ],
                            check=True,
                        )
                        print("  -> Rendering studio thumbnail...")
                        run_blender_helper("thumb", out_glb, thumb_path, meta_path)
                        meta = json.loads(meta_path.read_text(encoding="utf-8"))
                        model_url = out_glb_rel
                        fallback_url = None

                    elif convert_from == "step":
                        out_glb_rel = f"models/github/{mid}.glb"
                        out_glb = ROOT / out_glb_rel
                        if not effective_force and out_glb.exists() and thumb_path.exists() and mid in existing_map:
                            print("  -> Already built (use --force to rebuild)")
                            entry = {**existing_map[mid], **spec, "modelUrl": out_glb_rel, "thumbnail": thumb_rel}
                            catalog_models.append(entry)
                            continue
                        dl_path = tmp_dir / Path(repo_path).name
                        print(f"  -> Downloading STEP from GitHub ({repo}/{repo_path})...")
                        download_github_file(owner, repo, repo_path, dl_path, branch=branch)
                        print("  -> Converting .step -> .glb...")
                        convert_step_to_glb(dl_path, out_glb)
                        print("  -> Rendering studio thumbnail...")
                        run_blender_helper("thumb", out_glb, thumb_path, meta_path, apply_cad_mat=True)
                        meta = json.loads(meta_path.read_text(encoding="utf-8"))
                        model_url = out_glb_rel
                        fallback_url = None

                    else:
                        model_url = f"https://{owner}.github.io/{repo}/{repo_path}"
                        fallback_url = f"https://raw.githubusercontent.com/{owner}/{repo}/{branch}/{repo_path}"
                        if not effective_force and thumb_path.exists() and mid in existing_map:
                            print("  -> Thumbnail already cached (use --force to re-render)")
                            entry = {
                                **existing_map[mid],
                                **spec,
                                "modelUrl": model_url,
                                "fallbackUrl": fallback_url,
                                "thumbnail": thumb_rel,
                            }
                            catalog_models.append(entry)
                            continue
                        dl_path = tmp_dir / Path(repo_path).name
                        print(f"  -> Fetching remote model for stats & thumbnail ({repo}/{repo_path})...")
                        download_github_file(owner, repo, repo_path, dl_path, branch=branch)
                        is_stl = repo_path.lower().endswith(".stl")
                        run_blender_helper("thumb", dl_path, thumb_path, meta_path, apply_cad_mat=is_stl)
                        meta = json.loads(meta_path.read_text(encoding="utf-8"))

                entry = {
                    "id": mid,
                    "title": spec["title"],
                    "subtitle": spec["subtitle"],
                    "category": spec["category"],
                    "source": src,
                    "format": spec["format"],
                    "featured": bool(spec.get("featured", False)),
                    "year": spec.get("year", "2026"),
                    "description": spec["description"],
                    "tags": spec.get("tags", []),
                    "modelUrl": model_url,
                    "fallbackUrl": fallback_url,
                    "thumbnail": thumb_rel,
                    "sourceUrl": spec.get("sourceUrl"),
                    "liveSimUrl": spec.get("liveSimUrl"),
                    "repo": repo,
                    "stats": {
                        "meshes": meta.get("meshes", 0),
                        "triangles": meta.get("triangles", 0),
                        "bounds": meta.get("bounds", [0, 0, 0]),
                        "animations": meta.get("animations", []),
                        "fileSizeBytes": meta.get("fileSizeBytes", 0),
                    },
                }
                print(
                    f"  -> OK! {entry['stats']['meshes']} meshes, "
                    f"{entry['stats']['triangles']:,} tris, "
                    f"{entry['stats']['fileSizeBytes']/1024/1024:.2f} MB"
                )
                catalog_models.append(entry)
            except Exception as exc:
                print(f"  [WARN] Failed {mid}: {exc}")
                if repo:
                    failed_repos.add(repo)
                if mid in existing_map:
                    catalog_models.append(existing_map[mid])
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)

    output = {
        "generatedAt": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "owner": owner,
        "repository": f"{owner}/3d-model-showcase",
        "models": catalog_models,
        "simulations": cfg.get("simulations", []),
    }
    DATA_OUT.write_text(json.dumps(output, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\nWrote {len(catalog_models)} models + {len(output['simulations'])} simulations -> {DATA_OUT}")

    # Persist updated commit SHAs for successfully synced GitHub repos
    if repo_heads:
        prev_repos = load_sync_state().get("repos", {})
        merged_heads = {**prev_repos}
        for r, info in repo_heads.items():
            if r not in failed_repos:
                merged_heads[r] = info
        save_sync_state(merged_heads)
        print(f"Updated sync state -> {SYNC_STATE_OUT}")


def main():
    parser = argparse.ArgumentParser(description="Sync & convert GitHub + Google Drive 3D models")
    parser.add_argument("--only", nargs="*", help="Only process specific model IDs")
    parser.add_argument("--force", action="store_true", help="Force rebuild even if cached")
    parser.add_argument("--github-only", action="store_true", help="Only sync GitHub-sourced models")
    parser.add_argument("--changed-only", action="store_true", help="Only rebuild GitHub repos whose HEAD commit changed")
    parser.add_argument("--check-changes", action="store_true", help="Check whether any watched GitHub repo changed (no build)")
    parser.add_argument("--init-state", action="store_true", help="Initialize data/sync-state.json with current GitHub HEAD SHAs")
    parser.add_argument("--discover", action="store_true", help="Scan GitHub & Drive for uncataloged 3D files")
    args = parser.parse_args()

    if args.discover:
        discover_new_models()
    elif args.check_changes:
        check_github_changes()
    else:
        process_all(
            only_ids=args.only,
            force=args.force,
            github_only=args.github_only,
            changed_only=args.changed_only,
            init_state_only=args.init_state,
        )


if __name__ == "__main__":
    main()
