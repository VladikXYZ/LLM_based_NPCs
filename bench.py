import os
import sys
import json
import time
import argparse
import subprocess
import pandas
import questionary
from tqdm import tqdm

import utils

# ==============================================================================
# NPC & BENCHMARK CONFIGURATION
# ==============================================================================
SHARED_RPG_RULE = (
    "You are an NPC in a fantasy RPG. Reply with spoken dialogue only: "
    "no stage directions, actions, asterisks or quotation marks. "
    "Answer the player's exact question in at most 2 short sentences and volunteer nothing else. "
    "Use only facts from your knowledge base. Never invent names, places, people, items or events."
)
SEPARATOR = "|"
REASONING_RULE = [
    "DO NOT THINK. Reply with the dialogue immediately.",
    (
        f"OUTPUT FORMAT, mandatory in every reply: first a one-sentence plan of how you will answer "
        f"(not the answer itself), then exactly one {SEPARATOR} separator, then the spoken dialogue, "
        f"which must never be empty and is the only part the rules above apply to. "
        f"Example: Asked about the weather, I will grumble about the rain. {SEPARATOR} It has rained for three days."
    ),
]
REASONING_TAGS = (
    "<think>", "</think>", "<|channel>", "<channel|>",
    "<ifm|think>", "</ifm|think>", "<ifm|think_fast>", "</ifm|think_fast>",
    "<ifm|think_faster>", "</ifm|think_faster>"
)

# Load NPC and query datasets
try:
    with open(utils.NPCS_FILE, "r", encoding="utf-8") as f:
        NPC = json.load(f)[2]  # Garrick the Evil King (change index [0], [1], [2] to test other NPCs)
except Exception:
    NPC = {"name": "Garrick", "role": "", "profession": "Evil King"}

with open(utils.SHORTS_FILE, "r", encoding="utf-8") as f:
    SHORTS = json.load(f)
with open(utils.LONGS_FILE, "r", encoding="utf-8") as f:
    LONGS = json.load(f)

MESSAGES = [("short", SHORTS), ("long", LONGS)]
NUM_MESS = len(SHORTS + LONGS)

HEADER = ["MODEL", "TTFT", "T/s", "USER TOKENS", "NPC TOKENS", "TOTAL TIME", "ALL TOKENS", "DIALOGUE TTFT", "FORMAT OK", "PROMPT", "RESPONSE"]
ERROR_ROW = [-1 for _ in range(len(HEADER) - 2)]


def split_response(raw, reason=False):
    if any(tag in raw for tag in REASONING_TAGS):
        return "", "", False
    if not reason:
        ok = bool(raw.strip()) and SEPARATOR not in raw
        return "", raw.strip() if ok else "", ok
    if raw.count(SEPARATOR) != 1:
        return "", "", False
    plan, dialogue = (part.strip() for part in raw.split(SEPARATOR))
    ok = bool(plan and dialogue)
    return plan, dialogue if ok else "", ok


# ==============================================================================
# CLI ARGUMENTS
# ==============================================================================
def parse_args():
    parser = argparse.ArgumentParser(
        description="LLM NPC Benchmark — Hardware, Latency & Reasoning Benchmarking",
        formatter_class=argparse.RawTextHelpFormatter,
        epilog="""Examples:
  python bench.py                     # Interactive device selection
  python bench.py 0                   # Run all models on device 0 (auto-skips completed)
  python bench.py 0 -f                # Force re-run even if model is already in CSV
  python bench.py -d cpu              # Run on CPU
  python bench.py -d -1               # Run sequentially on ALL devices
  python bench.py 0 -m horizon        # Run only Horizon model on device 0
  python bench.py 0 -r                # Run with mini-reasoning enabled
  python bench.py --list-models       # List available models and exit
  python bench.py --list-devices      # List detected devices and exit
"""
    )
    parser.add_argument("device_pos", nargs="?", default=None, help="Device index or 'all' / '-1' (optional positional)")
    parser.add_argument("-d", "--device", default=None, help="Device index, name filter ('cpu', 'vulkan'), or '-1'/'all'")
    parser.add_argument("-m", "--models", nargs="+", default=None, help="Filter models by index or name substring (e.g. -m horizon)")
    parser.add_argument("-f", "--force", action="store_true", help="Force re-run even if model is already recorded in CSV")
    parser.add_argument("-r", "--reason", action="store_true", default=False, help="Enable mini-reasoning (plan | dialogue)")
    parser.add_argument("--no-reason", action="store_false", dest="reason", help="Disable mini-reasoning (direct dialogue)")
    parser.add_argument("-j", "--custom-jinja", action="store_true", default=True, help="Enable custom Jinja template")
    parser.add_argument("--no-jinja", action="store_false", dest="custom_jinja", help="Use default model tokenizer chat template")
    parser.add_argument("-t", "--timeout", type=int, default=67, help="Timeout per model in seconds (default: 67)")
    parser.add_argument("--list-devices", action="store_true", help="Print detected devices and exit")
    parser.add_argument("--list-models", action="store_true", help="Print available models and exit")
    return parser.parse_args()


# ==============================================================================
# BENCHMARK ENGINE
# ==============================================================================
class Benchmarker:
    def __init__(
        self,
        device_spec=None,
        model_filter=None,
        reason=False,
        custom_jinja=True,
        timeout=67,
        force=False,
    ):
        self.all_devices = utils.get_devices()
        self.all_models = utils.get_models()
        self.reason = reason
        self.custom_jinja = custom_jinja
        self.timeout = timeout
        self.force = force

        # 1. Filter models if specified
        if model_filter:
            filtered = []
            for mf in model_filter:
                mf_lower = str(mf).lower()
                for idx, m in enumerate(self.all_models):
                    if mf_lower == str(idx) or mf_lower in m["name"].lower() or mf_lower in m["path"].lower():
                        if m not in filtered:
                            filtered.append(m)
            self.models = filtered
            if not self.models:
                sys.exit(f"{utils.RED}No models matched filter: {model_filter}{utils.RESET}")
        else:
            self.models = self.all_models

        # 2. Resolve device
        self.device = self._resolve_device(device_spec)
        self.gpu_layers = -1 if self.device["type"] == "Vulkan" else 0
        os.environ["GGML_VK_VISIBLE_DEVICES"] = str(int(self.device["id"]) * (self.device["type"] == "Vulkan"))

        self._print_banner()
        self._run_benchmark()

    def _resolve_device(self, spec):
        if spec is None:
            choices = [f"{i} | {d['type']:<8} | {d['name']}" for i, d in enumerate(self.all_devices)]
            choice = questionary.select("Select device to benchmark:", choices=choices, qmark="🎮").ask()
            if not choice:
                sys.exit("Exited.")
            idx = int(choice.split("|")[0])
            return self.all_devices[idx]

        spec_str = str(spec).strip().lower()
        try:
            idx = int(spec_str)
            if 0 <= idx < len(self.all_devices):
                return self.all_devices[idx]
        except ValueError:
            pass

        for d in self.all_devices:
            if spec_str in d["name"].lower() or spec_str in d["type"].lower():
                return d

        sys.exit(f"{utils.RED}Could not resolve device: '{spec}'. Available: {[d['name'] for d in self.all_devices]}{utils.RESET}")

    def _print_banner(self):
        print(f"\n{utils.GREEN}======================================================================{utils.RESET}")
        print(f" 🎮 DEVICE:   {self.device['name']} ({self.device['type']})")
        print(f" 🧠 MODELS:   {len(self.models)} model(s) selected: {', '.join(m['name'] for m in self.models)}")
        print(f" ⚙️  MODE:     {'CUSTOM JINJA' if self.custom_jinja else 'DEFAULT JINJA'} | {'MINI-REASONING' if self.reason else 'ONESHOT (NO REASON)'}")
        print(f" ⏱️  TIMEOUT:  {self.timeout}s per model")
        if self.force:
            print(f" ⚠️  FORCE:    Enabled (re-running even if already in CSV)")
        print(f"{utils.GREEN}======================================================================{utils.RESET}\n")

    def _get_completed_models(self, csv_path):
        if not os.path.exists(csv_path):
            return set()
        try:
            df = pandas.read_csv(csv_path)
            if "MODEL" in df.columns:
                counts = df["MODEL"].value_counts()
                return set(counts[counts >= NUM_MESS].index)
        except Exception:
            return set()
        return set()

    def _save_model_results(self, csv_path, model_log):
        df = pandas.DataFrame(model_log, columns=HEADER).round(3)
        if not os.path.exists(csv_path):
            df.to_csv(csv_path, index=False, float_format="%.3f")
        else:
            try:
                existing_df = pandas.read_csv(csv_path)
                model_name = df["MODEL"].iloc[0]
                existing_df = existing_df[existing_df["MODEL"] != model_name]
                combined = pandas.concat([existing_df, df], ignore_index=True)
                combined.to_csv(csv_path, index=False, float_format="%.3f")
            except Exception:
                df.to_csv(csv_path, mode="a", header=False, index=False, float_format="%.3f")

    def _run_benchmark(self):
        dev_name = self.device["type"] + "_" + "_".join(self.device["name"].split())
        csv_path = f"{dev_name}.csv"
        log_path = f"{dev_name}.log"

        log_file = open(log_path, "a", encoding="utf-8")
        os.dup2(log_file.fileno(), sys.stderr.fileno())

        num_models = len(self.models)
        test_start = time.perf_counter()
        completed = self._get_completed_models(csv_path)
        rule = f"{SHARED_RPG_RULE} {NPC['role']} {REASONING_RULE[self.reason]}"

        if self.custom_jinja or self.reason:
            base_chat_history = []
            warmup_messages = []
        else:
            base_chat_history = [{"role": "system", "content": NPC.get("role", "") + NPC.get("shared_system_prompt", "")}]
            warmup_messages = base_chat_history[:] + [{"role": "user", "content": "warmup"}]

        for idx, model in enumerate(self.models):
            if not self.force and model["name"] in completed:
                print(f"[{idx+1}/{num_models}] {utils.BLUE}Skipping {model['name']} (already completed in {csv_path}){utils.RESET}")
                continue

            # Set context size and max tokens based on reason in the beginning of benchmark loop
            context_size = 4096 + self.reason * 2048
            max_tokens = 64 + self.reason * 32

            print(f"--- {model['name']} ---", file=sys.stderr)
            model_log = []
            llm = None
            chat_history = base_chat_history[:]
            print(f"[{idx+1}/{num_models}] Loading {model['name']} (ctx={context_size})... ", end="", flush=True)

            try:
                llm, formatter = utils.better_load(
                    model,
                    self.gpu_layers,
                    n_ctx=context_size,
                    rule=rule,
                    custom_jinja=self.custom_jinja,
                    reason=self.reason,
                    warmup=warmup_messages,
                    verbose=True,
                    seed=42,
                )
                if not llm:
                    raise utils.MyException("Loading error", "Failed to load model")

                model_start = time.perf_counter()
                is_long = True

                for name, mess in MESSAGES:
                    prev_n = utils.cache_warmup(llm, formatter, warmup_messages)
                    is_long ^= True

                    desc = f"{model['name'][:18]:<18} | {name}"
                    for i, user_input in tqdm(enumerate(mess), total=len(mess), desc=desc, unit="query", file=sys.stdout, dynamic_ncols=True):
                        chat_history.append({"role": "user", "content": user_input})
                        ttft, dialogue_ttft = self.timeout * 2, -1
                        start_time = time.perf_counter()
                        assistant_response = []
                        string_response = ""
                        print(f"[{model['name']}] {i}. {'long' if is_long else 'short'} query", file=sys.stderr, flush=True)

                        stream = llm.create_chat_completion(messages=chat_history, stream=True, max_tokens=max_tokens)
                        for chunk in stream:
                            current = time.perf_counter()
                            if current - model_start <= self.timeout:
                                delta = chunk["choices"][0]["delta"].get("content", "")
                                if delta:
                                    ttft = min(current - start_time, ttft)
                                    assistant_response.append(delta)
                                    string_response += delta
                                    if dialogue_ttft < 0 and split_response(string_response, reason=self.reason)[1]:
                                        dialogue_ttft = current - start_time
                            else:
                                raise utils.MyException("Timeout!", f"Ran out of time ({self.timeout} s)")

                        format_ok = split_response(string_response, reason=self.reason)[2]
                        if not format_ok:
                            dialogue_ttft = -1
                        total_time = time.perf_counter() - start_time
                        gen_time = total_time - ttft
                        t_out = len(assistant_response)
                        tps = (t_out - 1) / gen_time if gen_time > 0 else -1
                        all_tokens = llm.n_tokens
                        t_in = all_tokens - prev_n - t_out

                        chat_history.append({"role": "assistant", "content": string_response})
                        model_log.append([model["name"], ttft, tps, t_in, t_out, total_time, all_tokens, dialogue_ttft, int(format_ok), user_input, assistant_response])
                        prev_n = all_tokens

                    chat_history = base_chat_history[:]

                print(f"{utils.GREEN}✓ Finished!{utils.RESET}")

            except KeyboardInterrupt:
                print(f"\n{utils.RED}Interrupted during {model['name']}. Partial results NOT saved.{utils.RESET}")
                if "stream" in locals():
                    del stream
                utils.unload(llm)
                break

            except Exception as e:
                err_msg = getattr(e, "error_type", str(e))
                print(f"{utils.RED}✗ {err_msg}{utils.RESET}")
                model_log.append([model["name"]] + ERROR_ROW + [str(e)])
                done = len(model_log)
                for _ in range(NUM_MESS - done):
                    model_log.append([model["name"]] + ERROR_ROW + [-1])
            finally:
                if "stream" in locals():
                    del stream
                utils.unload(llm)

                if len(model_log) >= NUM_MESS:
                    self._save_model_results(csv_path, model_log)
                    print(f"  {utils.GREEN}Saved {model['name']} session to {csv_path}{utils.RESET}")

        total_elapsed = time.perf_counter() - test_start
        print(f"\nFinished in {total_elapsed:.2f} s")


def run_all_devices(args):
    devices = utils.get_devices()
    print(f"\n🚀 Running benchmark sequentially on {len(devices)} device(s)...")
    start_total = time.time()

    for idx, d in enumerate(devices):
        cmd = [sys.executable, "bench.py", "-d", str(idx)]
        if args.models:
            cmd.extend(["-m"] + args.models)
        if args.force:
            cmd.append("-f")
        if args.reason:
            cmd.append("-r")
        else:
            cmd.append("--no-reason")
        if args.custom_jinja:
            cmd.append("-j")
        else:
            cmd.append("--no-jinja")
        if args.timeout != 67:
            cmd.extend(["-t", str(args.timeout)])

        print(f"\n--- [{idx+1}/{len(devices)}] Launching {d['name']} ---")
        t0 = time.time()
        subprocess.run(cmd)
        print(f"Device {idx} finished in {time.time() - t0:.2f}s")

    print(f"\n{utils.GREEN}All devices completed in {time.time() - start_total:.2f}s{utils.RESET}")


def main():
    args = parse_args()

    if args.list_devices:
        print("\nDetected Devices:")
        for i, d in enumerate(utils.get_devices()):
            print(f"  [{i}] {d['type']:<8} | {d['name']}")
        return

    if args.list_models:
        print("\nAvailable Models:")
        for i, m in enumerate(utils.get_models()):
            print(f"  [{i}] {m['name']:<25} | family: {m.get('family', 'unknown'):<12}")
        return

    device_arg = args.device if args.device is not None else args.device_pos

    if device_arg in ("-1", "all"):
        run_all_devices(args)
        return

    Benchmarker(
        device_spec=device_arg,
        model_filter=args.models,
        reason=args.reason,
        custom_jinja=args.custom_jinja,
        timeout=args.timeout,
        force=args.force,
    )


if __name__ == "__main__":
    main()
