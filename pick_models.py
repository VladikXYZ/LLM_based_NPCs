#!/usr/bin/env python3
"""
Interactive Hugging Face Collection Picker.
Walks through models in a Hugging Face collection, lets you pick/accept a quant for each,
and saves them into data/all_models.json with valid=true/false.
"""

import os
import sys
import json
import argparse
import urllib.request
import urllib.error
import questionary

# Paste your Hugging Face collection URL or slug here (e.g. "https://huggingface.co/collections/user/slug" or "user/slug")
COLLECTION = "https://huggingface.co/collections/vladikxyz/llm-based-npcs"
ALL_MODELS_FILE = "data/all_models.json"
PRIORITY_QUANTS = ("q4_k_m", "ud-q4_k_m", "q4_0", "q2_k", "q2_0", "iq2_xs", "iq1_m", "iq1_s")


def hf_get_json(url: str, token: str = "") -> dict | list:
    headers = {"User-Agent": "LLM-NPC-Picker/1.0"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=20) as resp:
        return json.loads(resp.read().decode("utf-8"))


def normalize_collection_slug(raw: str) -> str:
    raw = raw.strip().rstrip("/")
    if "huggingface.co/collections/" in raw:
        raw = raw.split("huggingface.co/collections/", 1)[1]
    return raw


def format_size(num_bytes: int | None) -> str:
    if not num_bytes:
        return "? GB"
    gb = num_bytes / (1024 ** 3)
    return f"{gb:.2f} GB" if gb >= 1 else f"{num_bytes / (1024 ** 2):.0f} MB"


def sort_ggufs(files: list[dict]) -> list[dict]:
    def rank(item):
        name = os.path.basename(item["path"]).lower()
        for i, q in enumerate(PRIORITY_QUANTS):
            if q in name:
                return (0, i, name)
        return (1, 0, name)
    return sorted(files, key=rank)


def load_existing(path: str) -> list[dict]:
    if not os.path.exists(path):
        return []
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return []


def save_all_models(path: str, models: list[dict]):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(models, f, indent=2, ensure_ascii=False)


def main():
    parser = argparse.ArgumentParser(description="Pick GGUF models from a Hugging Face collection into data/all_models.json")
    parser.add_argument("-c", "--collection", default=COLLECTION, help="Collection slug or URL (defaults to COLLECTION constant at top of file)")
    parser.add_argument("-o", "--output", default=ALL_MODELS_FILE, help=f"Output JSON path (default: {ALL_MODELS_FILE})")
    parser.add_argument("--token", default=os.environ.get("HF_TOKEN", ""), help="Hugging Face token for private/gated collections")
    parser.add_argument("--include-existing", action="store_true", help="Do not skip repos already in all_models.json")
    args = parser.parse_args()

    raw_col = args.collection or questionary.text("Hugging Face collection URL or slug:").ask()
    if not raw_col:
        sys.exit("Exited.")
    slug = normalize_collection_slug(raw_col)

    print(f"🔍 Fetching collection: {slug}...")
    try:
        col_data = hf_get_json(f"https://huggingface.co/api/collections/{slug}", args.token)
    except Exception as e:
        sys.exit(f"❌ Failed to fetch collection '{slug}': {e}")

    items = [it for it in col_data.get("items", []) if it.get("type") == "model"]
    if not items:
        sys.exit("❌ No model items found in this collection.")

    existing_models = load_existing(args.output)
    existing_repos = {m.get("repo") for m in existing_models if m.get("repo")}

    print(f"📦 Found {len(items)} model(s) in collection.\n")

    for idx, item in enumerate(items, 1):
        repo = item["id"]
        if not args.include_existing and repo in existing_repos:
            print(f"[{idx}/{len(items)}] ⏭️  Already in {args.output}: {repo}")
            continue

        print(f"\n[{idx}/{len(items)}] 🧠 {repo}")
        try:
            tree = hf_get_json(f"https://huggingface.co/api/models/{repo}/tree/main?recursive=true", args.token)
            ggufs = sort_ggufs([f for f in tree if f.get("type") == "file" and f.get("path", "").endswith(".gguf")])
        except Exception as e:
            print(f"  ⚠️  Could not fetch files for {repo}: {e}")
            continue

        if not ggufs:
            print("  ⚠️  No .gguf files found in repo. Skipping.")
            continue

        choices = [f"{f['path']} ({format_size(f.get('size'))})" for f in ggufs]
        choices.extend(["⏭️  Skip this model", "🛑 Quit"])

        picked = questionary.select(f"Select quant for {repo}:", choices=choices).ask()
        if not picked or picked == "🛑 Quit":
            break
        if picked == "⏭️  Skip this model":
            continue

        quant_path = picked.rsplit(" (", 1)[0]
        default_name = repo.split("/")[-1].replace("-GGUF", "").replace("-gguf", "").replace("_", " ").replace("-", " ").strip()
        name = questionary.text("Display name:", default=default_name).ask() or default_name

        entry = {
            "name": name,
            "repo": repo,
            "quant": quant_path,
            "valid": True,
        }
        existing_models.append(entry)
        existing_repos.add(repo)
        save_all_models(args.output, existing_models)
        print(f"  ✅ Added {name} ({quant_path}) [valid={entry['valid']}]")

    print(f"\n🏁 Saved {len(existing_models)} total model(s) to {args.output}")


if __name__ == "__main__":
    main()
