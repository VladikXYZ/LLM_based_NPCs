#!/usr/bin/env python3
"""
Model Downloader for LLM-based NPCs.
Reads data/all_models.json (one quant per model) and downloads GGUF weights from Hugging Face.
"""

import os
import sys
import json
import argparse
import urllib.request
import urllib.error
from tqdm import tqdm


def find_repo_gguf(repo: str, quant: str, branch: str = "main", token: str = "") -> list[str]:
    """Query Hugging Face API for .gguf files matching a quant tag (e.g. 'Q4_K_M')."""
    api_url = f"https://huggingface.co/api/models/{repo}/tree/{branch}?recursive=true"
    headers = {"User-Agent": "LLM-NPC-Downloader/1.0"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    try:
        with urllib.request.urlopen(urllib.request.Request(api_url, headers=headers), timeout=20) as resp:
            items = json.loads(resp.read().decode("utf-8"))
        q_low = quant.lower()
        return [
            item["path"] for item in items
            if item.get("type") == "file"
            and item.get("path", "").endswith(".gguf")
            and q_low in os.path.basename(item["path"]).lower()
        ]
    except Exception as e:
        print(f"  ⚠️  Could not list files in {repo}: {e}")
        return []


def resolve_tasks(models: list[dict], out_dir: str, token: str = "") -> list[tuple[str, str, str]]:
    """Resolve JSON entries with valid=true into (name, url, dest_path) download tasks."""
    tasks = []
    for m in models:
        if not m.get("valid", False):
            continue
        name = m.get("name", "Model")
        repo = m.get("repo") or m.get("repo_id")
        branch = m.get("branch", "main")
        quant = m.get("quant", "")
        url = m.get("url", "")

        if url or quant.startswith("http"):
            raw_url = (url or quant).replace("/blob/", "/resolve/")
            dest = m.get("path") or os.path.join(out_dir, raw_url.split("?")[0].split("/")[-1])
            tasks.append((name, raw_url, dest))
        elif repo and quant:
            files = [quant] if quant.endswith(".gguf") else find_repo_gguf(repo, quant, branch, token)
            if not files:
                print(f"  ⚠️  No .gguf matching '{quant}' found in {repo}")
                continue
            for rel_file in files:
                file_url = f"https://huggingface.co/{repo}/resolve/{branch}/{rel_file}"
                dest = m.get("path") or os.path.join(out_dir, os.path.basename(rel_file))
                tasks.append((name, file_url, dest))
    return tasks


def download_file(url: str, dest_path: str, token: str = "", force: bool = False) -> bool:
    """Download file with tqdm progress bar, HTTP Range resume, and atomic rename."""
    if os.path.exists(dest_path) and not force:
        print(f"  ⏭️  Already exists ({os.path.getsize(dest_path) / (1024**2):.1f} MB): {dest_path}")
        return True

    os.makedirs(os.path.dirname(os.path.abspath(dest_path)), exist_ok=True)
    temp_path = dest_path + ".tmp"
    headers = {"User-Agent": "LLM-NPC-Downloader/1.0"}
    if token:
        headers["Authorization"] = f"Bearer {token}"

    existing = os.path.getsize(temp_path) if (os.path.exists(temp_path) and not force) else 0
    if existing > 0:
        headers["Range"] = f"bytes={existing}-"
        print(f"  🔄 Resuming from {existing / (1024**2):.1f} MB...")

    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=30) as resp:
            is_resume = existing > 0 and resp.status == 206
            total = (
                int(resp.headers["Content-Range"].split("/")[-1])
                if is_resume and resp.headers.get("Content-Range")
                else (int(resp.headers["Content-Length"]) if resp.headers.get("Content-Length") else None)
            )
            mode = "ab" if is_resume else "wb"
            initial = existing if is_resume else 0

            with tqdm(total=total, initial=initial, unit="B", unit_scale=True, unit_divisor=1024, desc=os.path.basename(dest_path), dynamic_ncols=True) as pbar:
                with open(temp_path, mode) as out_f:
                    while chunk := resp.read(1024 * 1024):
                        out_f.write(chunk)
                        pbar.update(len(chunk))

        os.replace(temp_path, dest_path)
        print(f"  ✅ Saved: {dest_path}")
        return True

    except urllib.error.HTTPError as e:
        if e.code in (401, 403):
            print(f"  ❌ HTTP {e.code}: Gated/private repo — pass --token hf_... or set HF_TOKEN.")
        elif e.code == 416 and os.path.exists(temp_path) and os.path.getsize(temp_path) > 0:
            os.replace(temp_path, dest_path)
            print(f"  ✅ Completed from temp: {dest_path}")
            return True
        else:
            print(f"  ❌ HTTP {e.code}: {url}")
        return False
    except Exception as e:
        print(f"  ❌ Download failed: {e}")
        return False


def main():
    parser = argparse.ArgumentParser(description="Download GGUF models from Hugging Face using data/all_models.json")
    parser.add_argument("-j", "--json", default="data/all_models.json", help="Models JSON path (default: data/all_models.json)")
    parser.add_argument("-d", "--dir", default="models", help="Download directory (default: models)")
    parser.add_argument("-f", "--force", action="store_true", help="Re-download even if file exists")
    parser.add_argument("--token", default=os.environ.get("HF_TOKEN", ""), help="Hugging Face token for gated models")
    parser.add_argument("--dry-run", action="store_true", help="Show resolved URLs and paths without downloading")
    args = parser.parse_args()

    if not os.path.exists(args.json):
        sys.exit(f"❌ File not found: {args.json}")

    with open(args.json, "r", encoding="utf-8") as f:
        models = json.load(f)

    tasks = resolve_tasks(models, args.dir, token=args.token)
    print(f"\n📦 {len(tasks)} file(s) queued from {args.json}")

    ok_count = 0
    for idx, (label, url, dest) in enumerate(tasks, 1):
        print(f"\n[{idx}/{len(tasks)}] {label}")
        if args.dry_run:
            print(f"  URL:    {url}")
            print(f"  Target: {dest}")
            continue
        if download_file(url, dest, token=args.token, force=args.force):
            ok_count += 1

    if not args.dry_run:
        print(f"\n🏁 Done! {ok_count}/{len(tasks)} succeeded.")


if __name__ == "__main__":
    main()
