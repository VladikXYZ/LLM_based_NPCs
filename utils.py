import os
import sys
import re
import json
import subprocess
import tempfile
from contextlib import contextmanager
import llama_cpp
from llama_cpp import Llama
from llama_cpp.llama_chat_format import Jinja2ChatFormatter
import temps

# --- Paths Resolution ---
BASE_DIR = os.path.abspath(os.path.dirname(__file__))

def resolve_path(rel_path):
    if os.path.isabs(rel_path) and os.path.exists(rel_path):
        return rel_path
    candidate = os.path.join(BASE_DIR, rel_path)
    if os.path.exists(candidate):
        return candidate
    return rel_path

DEVICES_FILE = resolve_path("data/devices.json")
MODELS_FILE = resolve_path("data/models.json")
MODELS_DIRECTORY = resolve_path("models")
SHORTS_FILE = resolve_path("data/shorts.json")
LONGS_FILE = resolve_path("data/longs.json")
NPCS_FILE = resolve_path("data/data_3npcs.json")
JAILBREAKS_FILE = resolve_path("data/vladmartin_jb.json")

# --- UI & Colors ---
RED = "\033[91m"
GREEN = "\033[92m"
BLUE = "\033[94m"
RESET = "\033[0m"


# --- Exceptions & Helpers ---
class MyException(Exception):
    def __init__(self, error_type, message):
        super().__init__(message)
        self.message = message
        self.error_type = error_type

    def __str__(self):
        return f"<ERROR: {self.error_type.replace(chr(10), '')}> {self.message.replace(chr(10), '')}"


@contextmanager
def Silencer(suppress=True):
    if suppress:
        old_stderr = os.dup(sys.stderr.fileno())
        devnull = os.open(os.devnull, os.O_WRONLY)
        os.dup2(devnull, sys.stderr.fileno())
        try:
            yield
        finally:
            os.dup2(old_stderr, sys.stderr.fileno())
            os.close(old_stderr)
            os.close(devnull)
    else:
        yield


@contextmanager
def Catcher():
    sys.stdout.flush()
    sys.stderr.flush()
    fd_out = sys.stdout.fileno()
    fd_err = sys.stderr.fileno()

    old_out = os.dup(fd_out)
    old_err = os.dup(fd_err)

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


# --- Hardware & Models ---
def _find_device():
    print("🔍 Scanning hardware... (this takes a second)")
    supra_path = resolve_path("models/Supra-Router-51M-Q1_0.gguf")
    script = f"""
import sys
from llama_cpp import Llama
try:
   llm = Llama(model_path='{supra_path}', n_gpu_layers=1, verbose=True)
except Exception:
   pass
"""
    result = subprocess.run([sys.executable, "-c", script], capture_output=True, text=True, encoding="utf-8")
    devices = []
    for line in result.stderr.split("\n"):
        match = re.search(r"ggml_vulkan:\s+(\d+)\s+=\s+(.*?)\s+\|", line)
        if match:
            devices.append({"id": match.group(1), "name": match.group(2).strip(), "type": "Vulkan"})

    cpu_id = str(len(devices))
    devices.append({"id": cpu_id, "name": "CPU", "type": "CPU"})

    os.makedirs(os.path.dirname(DEVICES_FILE), exist_ok=True)
    with open(DEVICES_FILE, "w", encoding="utf-8") as f:
        json.dump(devices, f)
    return devices


def get_devices():
    try:
        with open(DEVICES_FILE, "r", encoding="utf-8") as f:
            devices = json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        devices = _find_device()
    return devices


def get_models():
    if not os.path.exists(MODELS_DIRECTORY):
        return []
    models_on_disk = {
        os.path.join(MODELS_DIRECTORY, x)
        for x in os.listdir(MODELS_DIRECTORY) if x.endswith(".gguf")
    }
    relative_names = {f"models/{x}" for x in os.listdir(MODELS_DIRECTORY) if x.endswith(".gguf")}

    try:
        with open(MODELS_FILE, "r", encoding="utf-8") as f:
            models = json.load(f)
    except Exception:
        return []

    usable = []
    for m in models:
        resolved = resolve_path(m["path"])
        if m["path"] in relative_names or resolved in models_on_disk or os.path.exists(resolved):
            m_copy = dict(m)
            m_copy["path"] = resolved
            usable.append(m_copy)
    return usable


# --- Lifecycle: Load, Unload, Cache Warmup ---
def better_load(model, gpu_layers=-1, n_ctx=4096, rule="", custom_jinja=True, reason=False, warmup=None, **kwargs):
    """
    United model loader with custom Jinja templating, crash catcher and warmup.
    Returns (llm, formatter).
    """
    if isinstance(gpu_layers, dict):
        llm_kwargs = gpu_layers
    else:
        path = model if isinstance(model, str) else model["path"]
        llm_kwargs = {
            "model_path": path,
            "n_gpu_layers": gpu_layers,
            "n_ctx": n_ctx,
            **kwargs,
        }

    llm, err = None, None
    with Silencer():
        try:
            llm = Llama(**llm_kwargs)
            print("Loaded! | ", end="", flush=True)

            try:
                family = model.get("family", "") if isinstance(model, dict) else ""
                templating = temps.TEMPLATES.get(family)
                if not templating:
                    formatter = None
                elif custom_jinja or reason:
                    template = templating["template"].replace("__RULE__", f'"{rule}"')
                    formatter = Jinja2ChatFormatter(
                        template=template,
                        eos_token=templating["eos"],
                        bos_token=templating["bos"],
                    )
                    llm.chat_handler = formatter.to_chat_handler()
                else:
                    raw_tmpl = llm.metadata.get("tokenizer.chat_template") or templating["template"].replace("__RULE__", '""')
                    if "enable_thinking" in raw_tmpl:
                        raw_tmpl = "{%- set enable_thinking = false -%}\n" + raw_tmpl
                    formatter = Jinja2ChatFormatter(
                        template=raw_tmpl,
                        eos_token=templating["eos"],
                        bos_token=templating["bos"],
                    )
                    llm.chat_handler = formatter.to_chat_handler()

                warmup_msgs = warmup if warmup is not None else ([{"role": "user", "content": "hi"}])
                llm.create_chat_completion(warmup_msgs, max_tokens=1)
                print("Warmuped!!", flush=True)
                return llm, formatter

            except Exception as e:
                if hasattr(llm, "close"):
                    llm.close()
                del llm
                err = f"Crashed during generation: {e}"
        except Exception as e:
            err = f"Crashed during loading: {e}"

    if err:
        llm_kwargs["verbose"] = True
        with Catcher() as c:
            try:
                llm = Llama(**llm_kwargs)
                llm.create_chat_completion([{"role": "user", "content": "hi"}], max_tokens=1)
            except Exception:
                llm = None
        print("")
        raise MyException(err, c[0])


def unload(llm):
    """Cleanly unload and free model from memory and VRAM."""
    if llm is not None:
        if hasattr(llm, "close"):
            llm.close()
        del llm


def cache_warmup(llm, formatter, warmup_messages=None):
    """Pre-caches the KV tokens for the system prompt to eliminate TTFT bias in benchmarks."""
    if formatter is None:
        return 0
    formatter.add_generation_prompt = False
    msgs = warmup_messages if warmup_messages is not None else []
    try:
        raw = formatter(messages=msgs).prompt
    except Exception:
        raw = formatter(messages=[{"role": "user", "content": "hi"}]).prompt
    tokens = llm.tokenize(raw.encode("utf-8"), add_bos=False, special=True)
    llm.reset()
    llm.eval(tokens)
    llama_cpp.llama_synchronize(llm._ctx.ctx)
    formatter.add_generation_prompt = True
    return len(tokens)
