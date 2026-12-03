import os
import sys
import re
import json
import subprocess
import tempfile
from contextlib import contextmanager
import questionary
import llama_cpp
from llama_cpp import Llama
from llama_cpp.llama_chat_format import Jinja2ChatFormatter
import temps

# --- Paths ---
DEVICES_FILE = "data/devices.json"
MODELS_FILE = "data/all_models.json"
MODELS_DIRECTORY = "models"
SHORTS_FILE = "data/shorts.json"
LONGS_FILE = "data/longs.json"
NPCS_FILE = "data/data_3npcs.json"
JAILBREAKS_FILE = "data/vladmartin_jb.json"

# --- UI & Colors ---
RED = "\033[91m"
GREEN = "\033[92m"
BLUE = "\033[94m"
RESET = "\033[0m"

LAST_ERROR = ""


class MyException(Exception):
    def __init__(self, error_type, message):
        super().__init__(message)
        self.error_type = error_type
        self.message = message

    def __str__(self):
        return f"<ERROR: {self.error_type.replace(chr(10), '')}> {self.message.replace(chr(10), '')}"


@contextmanager
def Silencer(suppress=True):
    if not suppress:
        yield
        return
    old_stderr = os.dup(sys.stderr.fileno())
    devnull = os.open(os.devnull, os.O_WRONLY)
    os.dup2(devnull, sys.stderr.fileno())
    try:
        yield
    finally:
        os.dup2(old_stderr, sys.stderr.fileno())
        os.close(old_stderr)
        os.close(devnull)


@contextmanager
def Catcher():
    sys.stdout.flush()
    sys.stderr.flush()
    fd_out, fd_err = sys.stdout.fileno(), sys.stderr.fileno()
    old_out, old_err = os.dup(fd_out), os.dup(fd_err)
    with tempfile.TemporaryFile() as tmp:
        os.dup2(tmp.fileno(), fd_out)
        os.dup2(tmp.fileno(), fd_err)
        logs = [""]
        try:
            yield logs
        finally:
            sys.stdout.flush()
            sys.stderr.flush()
            os.dup2(old_out, fd_out)
            os.dup2(old_err, fd_err)
            os.close(old_out)
            os.close(old_err)
            tmp.seek(0)
            logs[0] = tmp.read().decode("utf-8", errors="replace")


def _find_device():
    print("🔍 Scanning hardware... (this takes a second)")
    script = (
        "from llama_cpp import Llama\n"
        "try: Llama(model_path='models/Supra-Router-51M-Q1_0.gguf', n_gpu_layers=1, verbose=True)\n"
        "except Exception: pass\n"
    )
    res = subprocess.run([sys.executable, "-c", script], capture_output=True, text=True, encoding="utf-8")
    devices = [
        {"id": m.group(1), "name": m.group(2).strip(), "type": "Vulkan"}
        for line in res.stderr.splitlines()
        if (m := re.search(r"ggml_vulkan:\s+(\d+)\s+=\s+(.*?)\s+\|", line))
    ]
    devices.append({"id": str(len(devices)), "name": "CPU", "type": "CPU"})
    os.makedirs(os.path.dirname(DEVICES_FILE), exist_ok=True)
    with open(DEVICES_FILE, "w", encoding="utf-8") as f:
        json.dump(devices, f)
    return devices


def get_devices():
    try:
        with open(DEVICES_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return _find_device()


def resolve_device(spec=None, devices=None):
    devices = devices or get_devices()
    if spec is None:
        choices = [f"{i} | {d['type']:<8} | {d['name']}" for i, d in enumerate(devices)]
        choice = questionary.select("Select device:", choices=choices, qmark="🎮").ask()
        if not choice:
            sys.exit("Exited.")
        return devices[int(choice.split("|")[0])]

    s = str(spec).strip().lower()
    if s.isdigit() and int(s) < len(devices):
        return devices[int(s)]
    for d in devices:
        if s in d["name"].lower() or s in d["type"].lower():
            return d
    sys.exit(f"{RED}Device not found: '{spec}'. Available: {[d['name'] for d in devices]}{RESET}")


def resolve_model_path(model):
    if isinstance(model, str):
        return model
    if model.get("path"):
        return model["path"]
    source = model.get("quant") or model.get("url") or ""
    filename = os.path.basename(source.split("?")[0])
    return os.path.join(MODELS_DIRECTORY, filename) if filename else ""


def get_models():
    if not os.path.exists(MODELS_DIRECTORY):
        return []
    try:
        with open(MODELS_FILE, "r", encoding="utf-8") as f:
            models = []
            for m in json.load(f):
                if not m.get("valid", True):
                    continue
                path = resolve_model_path(m)
                if path and os.path.exists(path):
                    models.append({**m, "path": path})
            return models
    except Exception:
        return []


def better_load(model, gpu_layers=-1, n_ctx=4096, rule="", custom_jinja=True, reason=False, warmup=None, **kwargs):
    """Unified model loader with custom Jinja templating, safe failure handling, and warmup."""
    global LAST_ERROR
    LAST_ERROR = ""

    path = resolve_model_path(model)
    if not path or not os.path.exists(path):
        LAST_ERROR = f"Model file not found: {path}"
        print(f"{RED}✗ {LAST_ERROR}{RESET}")
        return None, None

    llm_kwargs = {"model_path": path, "n_gpu_layers": gpu_layers, "n_ctx": n_ctx, **kwargs}
    llm, formatter, err = None, None, None

    with Catcher() as captured:
        try:
            llm = Llama(**llm_kwargs)
            family = model.get("family", "") if isinstance(model, dict) else ""
            templating = temps.TEMPLATES.get(family)

            if templating:
                if custom_jinja or reason:
                    tmpl = templating["template"].replace("__RULE__", json.dumps(rule))
                else:
                    tmpl = llm.metadata.get("tokenizer.chat_template") or templating["template"].replace("__RULE__", '""')
                    if "enable_thinking" in tmpl:
                        tmpl = "{%- set enable_thinking = false -%}\n" + tmpl

                formatter = Jinja2ChatFormatter(template=tmpl, eos_token=templating["eos"], bos_token=templating["bos"])
                llm.chat_handler = formatter.to_chat_handler()

            llm.create_chat_completion(warmup or [{"role": "user", "content": "hi"}], max_tokens=1)
        except Exception as e:
            unload(llm)
            llm = None
            err = f"Load failed: {e}"

    if err:
        logs = captured[0].strip() if captured and captured[0] else ""
        LAST_ERROR = f"{err}" + (f" | {logs[-300:]}" if logs else "")
        print(f"{RED}✗ {err}{RESET}")
        if logs:
            print(logs, file=sys.stderr)
        return None, None

    print("Loaded! | Warmuped!!", flush=True)
    return llm, formatter


def unload(llm):
    if llm is not None:
        if hasattr(llm, "close"):
            llm.close()
        del llm


def cache_warmup(llm, formatter, warmup_messages=None):
    """Pre-caches KV tokens for the system prompt to eliminate TTFT bias."""
    if formatter is None:
        return 0
    formatter.add_generation_prompt = False
    try:
        raw = formatter(messages=warmup_messages or []).prompt
    except Exception:
        raw = formatter(messages=[{"role": "user", "content": "hi"}]).prompt
    tokens = llm.tokenize(raw.encode("utf-8"), add_bos=False, special=True)
    llm.reset()
    if tokens:
        llm.eval(tokens)
        llama_cpp.llama_synchronize(llm._ctx.ctx)
    formatter.add_generation_prompt = True
    return len(tokens)
