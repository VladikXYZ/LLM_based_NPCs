import os
import sys
import json
import time
import argparse
import subprocess
import pandas
from tqdm import tqdm

import utils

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
    "<ifm|think_faster>", "</ifm|think_faster>",
)

try:
    with open(utils.NPCS_FILE, "r", encoding="utf-8") as f:
        NPC = json.load(f)[2]
except Exception:
    NPC = {"name": "Garrick", "role": "", "profession": "Evil King"}

with open(utils.SHORTS_FILE, "r", encoding="utf-8") as f:
    SHORTS = json.load(f)
with open(utils.LONGS_FILE, "r", encoding="utf-8") as f:
    LONGS = json.load(f)

MESSAGES = [("short", SHORTS), ("long", LONGS)]
NUM_MESS = len(SHORTS + LONGS)
HEADER = ["MODEL", "TTFT", "T/s", "USER TOKENS", "NPC TOKENS", "TOTAL TIME", "ALL TOKENS", "DIALOGUE TTFT", "FORMAT OK", "PROMPT", "RESPONSE"]
ERROR_ROW = [-1] * (len(HEADER) - 2)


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


def get_completed_models(csv_path):
    if not os.path.exists(csv_path):
        return set()
    try:
        df = pandas.read_csv(csv_path)
        if "MODEL" in df.columns:
            counts = df["MODEL"].value_counts()
            return set(counts[counts >= NUM_MESS].index)
    except Exception:
        pass
    return set()


def save_model_results(csv_path, model_log):
    df = pandas.DataFrame(model_log, columns=HEADER).round(3)
    if os.path.exists(csv_path):
        try:
            existing = pandas.read_csv(csv_path)
            df = pandas.concat([existing[existing["MODEL"] != df["MODEL"].iloc[0]], df], ignore_index=True)
        except Exception:
            df.to_csv(csv_path, mode="a", header=False, index=False, float_format="%.3f")
            return
    df.to_csv(csv_path, index=False, float_format="%.3f")


def run_benchmark(device, reason=False, custom_jinja=False):
    models = utils.get_models()
    gpu_layers = -1 if device["type"] == "Vulkan" else 0
    os.environ["GGML_VK_VISIBLE_DEVICES"] = str(int(device["id"]) * (device["type"] == "Vulkan"))

    print(f"\n{utils.GREEN}{'=' * 70}{utils.RESET}")
    print(f" 🎮 DEVICE:   {device['name']} ({device['type']})")
    print(f" 🧠 MODELS:   {len(models)} model(s): {', '.join(m['name'] for m in models)}")
    print(f" ⚙️  MODE:     {'CUSTOM JINJA' if custom_jinja else 'DEFAULT JINJA'} | {'MINI-REASONING' if reason else 'ONESHOT (NO REASON)'}")
    print(f" ⏱️  TIMEOUT:  {TIMEOUT}s per query")
    print(f"{utils.GREEN}{'=' * 70}{utils.RESET}\n")

    jinja_tag = "custom_jinja" if custom_jinja else "default_jinja"
    reason_tag = "reason" if reason else "oneshot"
    dev_name = f"{device['type']}_{'_'.join(device['name'].split())}_{jinja_tag}_{reason_tag}"
    csv_path, log_path = f"{dev_name}.csv", f"{dev_name}.log"
    log_file = open(log_path, "a", encoding="utf-8")
    os.dup2(log_file.fileno(), sys.stderr.fileno())

    test_start = time.perf_counter()
    completed = get_completed_models(csv_path)
    rule = f"{SHARED_RPG_RULE} {NPC['role']} {REASONING_RULE[reason]}"

    if custom_jinja or reason:
        base_history, warmup = [], []
    else:
        base_history = [{"role": "system", "content": rule}]
        warmup = base_history[:]

    for idx, model in enumerate(models):
        if model["name"] in completed:
            print(f"[{idx+1}/{len(models)}] {utils.BLUE}Skipping {model['name']} (already completed in {csv_path}){utils.RESET}")
            continue

        context_size = 4096 + reason * 2048
        max_tokens = 64 + reason * 32
        timeout = 2 + (max_tokens/6)
        print(f"--- {model['name']} ---", file=sys.stderr)
        print(f"[{idx+1}/{len(models)}] Loading {model['name']} (ctx={context_size})... ", end="", flush=True)

        model_log, llm, stream = [], None, None
        chat_history = base_history[:]

        try:
            llm, formatter = utils.better_load(
                model, gpu_layers, n_ctx=context_size, rule=rule,
                custom_jinja=custom_jinja, reason=reason, warmup=warmup, verbose=True, seed=42,
            )
            if not llm:
                raise utils.MyException("Loading error", utils.LAST_ERROR or "Failed to load model")

            # Untimed warmup pass to ensure weights & shaders are hot in memory
            llm.create_chat_completion(messages=chat_history[:] + [{"role": "user", "content": "Hello, introduce yourself briefly."}], max_tokens=8, stream=False)
            llm.reset()

            for name, mess in MESSAGES:
                prev_n = utils.cache_warmup(llm, formatter, warmup)
                desc = f"{model['name'][:18]:<18} | {name}"

                for i, user_input in tqdm(enumerate(mess), total=len(mess), desc=desc, unit="query", file=sys.stdout, dynamic_ncols=True):
                    chat_history.append({"role": "user", "content": user_input})
                    ttft, dialogue_ttft = timeout * 2, -1
                    start_time = time.perf_counter()
                    assistant_response, string_response = [], ""
                    print(f"[{model['name']}] {i}. {name} query", file=sys.stderr, flush=True)

                    stream = llm.create_chat_completion(messages=chat_history, stream=True, max_tokens=max_tokens)
                    for chunk in stream:
                        current = time.perf_counter()
                        if current - start_time > timeout:
                            raise utils.MyException("Timeout!", f"Ran out of time ({TIMEOUT} s)")
                        delta = chunk["choices"][0]["delta"].get("content", "")
                        if delta:
                            ttft = min(current - start_time, ttft)
                            assistant_response.append(delta)
                            string_response += delta
                            if dialogue_ttft < 0 and split_response(string_response, reason)[1]:
                                dialogue_ttft = current - start_time

                    format_ok = split_response(string_response, reason)[2]
                    if not format_ok:
                        dialogue_ttft = -1
                    total_time = time.perf_counter() - start_time
                    t_out = len(assistant_response)
                    if t_out == 0:
                        ttft = -1
                    gen_time = (total_time - ttft) if ttft >= 0 else 0
                    tps = (t_out - 1) / gen_time if (t_out > 1 and gen_time > 0) else -1
                    all_tokens = llm.n_tokens
                    t_in = max(0, all_tokens - prev_n - t_out)

                    chat_history.append({"role": "assistant", "content": string_response})
                    model_log.append([model["name"], ttft, tps, t_in, t_out, total_time, all_tokens, dialogue_ttft, int(format_ok), user_input, assistant_response])
                    prev_n = all_tokens

                chat_history = base_history[:]

            print(f"{utils.GREEN}✓ Finished!{utils.RESET}")

        except KeyboardInterrupt:
            print(f"\n{utils.RED}Interrupted during {model['name']}. Partial results NOT saved.{utils.RESET}")
            break
        except Exception as e:
            print(f"{utils.RED}✗ {getattr(e, 'error_type', str(e))}{utils.RESET}")
            model_log.append([model["name"]] + ERROR_ROW + [str(e)])
            model_log.extend([[model["name"]] + ERROR_ROW + [-1]] * (NUM_MESS - len(model_log)))
        finally:
            if stream is not None:
                del stream
            utils.unload(llm)
            if len(model_log) >= NUM_MESS:
                save_model_results(csv_path, model_log)
                print(f"  {utils.GREEN}Saved {model['name']} session to {csv_path}{utils.RESET}")

    print(f"\nFinished in {time.perf_counter() - test_start:.2f} s")


def run_all_devices(args):
    devices = utils.get_devices()
    print(f"\n🚀 Running benchmark sequentially on {len(devices)} device(s)...")
    start_total = time.time()
    for idx, d in enumerate(devices):
        cmd = [sys.executable, "bench.py", "--device", str(idx)]
        if args.reason:
            cmd.append("-r")
        if args.custom_jinja:
            cmd.append("-j")
        print(f"\n--- [{idx+1}/{len(devices)}] Launching {d['name']} ---")
        t0 = time.time()
        subprocess.run(cmd)
        print(f"Device {idx} finished in {time.time() - t0:.2f}s")
    print(f"\n{utils.GREEN}All devices completed in {time.time() - start_total:.2f}s{utils.RESET}")


def main():
    parser = argparse.ArgumentParser(description="LLM NPC Benchmark — Hardware, Latency & Reasoning Benchmarking")
    parser.add_argument("-d", "--device", default=None, help="Device index, name filter ('cpu', 'vulkan'), or '-1'/'all'")
    parser.add_argument("-r", action="store_true", default=False, dest="reason", help="Enable mini-reasoning (plan | dialogue)")
    parser.add_argument("-j", action="store_true", default=False, dest="custom_jinja", help="Enable custom Jinja template")
    parser.add_argument("--list_devices", "--list-devices", action="store_true", help="Print detected devices and exit")
    parser.add_argument("--list_models", "--list-models", action="store_true", help="Print available models and exit")
    args = parser.parse_args()

    if args.list_devices:
        for i, d in enumerate(utils.get_devices()):
            print(f"  [{i}] {d['type']:<8} | {d['name']}")
        return

    if args.list_models:
        for i, m in enumerate(utils.get_models()):
            print(f"  [{i}] {m['name']:<25} | family: {m.get('family', 'unknown'):<12}")
        return

    if args.device in ("-1", "all"):
        run_all_devices(args)
        return

    run_benchmark(utils.resolve_device(args.device), reason=args.reason, custom_jinja=args.custom_jinja)


if __name__ == "__main__":
    main()
