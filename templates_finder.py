import os
import argparse
from llama_cpp import Llama
import utils

MODEL_DIR = "models/"
OUTPUT_FILE = "outcomes/extracted_templates_flash.txt"


def find_gguf_files(model_dir, recursive=False):
    if not os.path.exists(model_dir):
        return []
    if recursive:
        found = []
        for root, dirs, files in os.walk(model_dir):
            dirs[:] = [d for d in sorted(dirs) if d != "hidden"]
            for f in sorted(files):
                if f.endswith(".gguf"):
                    found.append(os.path.relpath(os.path.join(root, f), model_dir))
        return sorted(found)
    return sorted([f for f in os.listdir(model_dir) if f.endswith(".gguf")])


def get_special_token(llm, meta_key):
    tok_id = llm.metadata.get(meta_key)
    if tok_id is None:
        return ""
    try:
        return llm.detokenize([int(tok_id)], special=True).decode("utf-8", errors="replace")
    except Exception:
        return ""


def main():
    parser = argparse.ArgumentParser(description="Scan GGUF models and extract all unique chat templates.")
    parser.add_argument("-d", "--dir", default=MODEL_DIR, help=f"Directory containing .gguf models (default: {MODEL_DIR})")
    parser.add_argument("-o", "--output", default=OUTPUT_FILE, help=f"Output text file (default: {OUTPUT_FILE})")
    parser.add_argument("-r", "--recursive", action="store_true", help="Recursively scan subdirectories (excluding 'hidden')")
    args = parser.parse_args()

    gguf_files = find_gguf_files(args.dir, recursive=args.recursive)
    print(f"Scanning {len(gguf_files)} models for chat templates...")

    # Dictionary to cache unique templates.
    # Key: template string, Value: list of (model_file, bos, eos).
    template_cache = {}
    no_template_models = []
    failed_models = []

    for model_file in gguf_files:
        model_path = os.path.join(args.dir, model_file)
        print(f"Reading metadata from: {model_file}")

        llm = None
        try:
            # Load only metadata & vocab without allocating model weights to RAM/VRAM
            with utils.Silencer():
                llm = Llama(model_path=model_path, vocab_only=True, verbose=False)

            template = llm.metadata.get("tokenizer.chat_template")
            bos = get_special_token(llm, "tokenizer.ggml.bos_token_id")
            eos = get_special_token(llm, "tokenizer.ggml.eos_token_id")

            if template:
                template_cache.setdefault(template, []).append((model_file, bos, eos))
                print(f"  -> Extracted template for {model_file} (bos={bos!r}, eos={eos!r})")
            else:
                no_template_models.append(model_file)
                print(f"  -> No chat template found in metadata for {model_file}")

        except Exception as e:
            print(f"  -> Failed to read {model_file}: {e}")
            failed_models.append(model_file)
        finally:
            utils.unload(llm)

    print(f"\nWriting {len(template_cache)} unique template(s) to {args.output}...")
    os.makedirs(os.path.dirname(os.path.abspath(args.output)), exist_ok=True)

    with open(args.output, "w", encoding="utf-8") as out_f:
        out_f.write(f"Found {len(template_cache)} unique templates across {len(gguf_files)} files.\n")
        out_f.write("=" * 50 + "\n\n")

        for template, models in template_cache.items():
            out_f.write(f"Models using this template ({len(models)}):\n")
            for m, bos, eos in models:
                out_f.write(f"  - {m} (bos={bos!r}, eos={eos!r})\n")
            out_f.write("\nTemplate:\n")
            out_f.write(f"{template}\n")
            out_f.write("-" * 50 + "\n\n")

        if no_template_models:
            out_f.write("Models with NO chat template found:\n")
            for m in no_template_models:
                out_f.write(f"  - {m}\n")
            out_f.write("\n")

        if failed_models:
            out_f.write("Failed:\n")
            for m in failed_models:
                out_f.write(f"  - {m}\n")

    print(f"Done! All templates saved to {args.output}")


if __name__ == "__main__":
    main()
