import os
import sys
import argparse
import questionary
import utils


def main():
    parser = argparse.ArgumentParser(description="Interactive chat with a specific LLM model")
    parser.add_argument("-d", "--device", default=None, help="Device index or name ('cpu', 'vulkan')")
    parser.add_argument("-r", action="store_true", default=False, dest="reason", help="Enable mini-reasoning")
    parser.add_argument("-j", action="store_true", default=False, dest="custom_jinja", help="Use custom Jinja template")
    parser.add_argument("--list_devices", "--list-devices", action="store_true", help="Print detected devices and exit")
    parser.add_argument("--list_models", "--list-models", action="store_true", help="Print available models and exit")
    args = parser.parse_args()

    devices, models = utils.get_devices(), utils.get_models()

    if args.list_devices:
        for i, d in enumerate(devices):
            print(f"  [{i}] {d['type']:<8} | {d['name']}")
        return

    if args.list_models:
        for i, m in enumerate(models):
            print(f"  [{i}] {m['name']:<25} | family: {m.get('family', 'unknown'):<12}")
        return

    if not models:
        sys.exit(f"{utils.RED}No models found in {utils.MODELS_DIRECTORY}!{utils.RESET}")

    device = utils.resolve_device(args.device, devices)
    choice = questionary.select("Model:", choices=[f"{i} | {m['name']}" for i, m in enumerate(models)]).ask()
    if not choice:
        sys.exit("Exited.")
    model = models[int(choice.split("|")[0])]

    os.environ["GGML_VK_VISIBLE_DEVICES"] = str(int(device["id"]) * (device["type"] == "Vulkan"))
    gpu_layers = -1 if device["type"] == "Vulkan" else 0
    system_prompt = "You are a helpful assistant."

    print(f"Loading {model['name']} on {device['name']}... ", end="", flush=True)
    llm, _ = utils.better_load(
        model, gpu_layers, n_ctx=4096 + args.reason * 2048,
        rule=system_prompt, custom_jinja=args.custom_jinja, reason=args.reason, temperature=0.7,
    )
    if not llm:
        sys.exit(1)

    base_history = [] if (args.custom_jinja or args.reason) else [{"role": "system", "content": system_prompt}]
    history = base_history[:]
    print(f"{utils.GREEN}Ready. ('/reset' to clear, '/exit' to quit):{utils.RESET}")

    try:
        while True:
            msg = input(f"\n{utils.GREEN}You:{utils.RESET} ").strip()
            if not msg:
                continue
            if msg in ("/exit", "/quit"):
                break
            if msg == "/reset":
                history = base_history[:]
                print(f"{utils.BLUE}History cleared.{utils.RESET}")
                continue

            history.append({"role": "user", "content": msg})
            print(f"\n{utils.BLUE}AI:{utils.RESET} ", end="", flush=True)
            resp = ""
            for chunk in llm.create_chat_completion(messages=history, stream=True, max_tokens=1024):
                delta = chunk["choices"][0]["delta"].get("content", "")
                if delta:
                    resp += delta
                    print(delta, end="", flush=True)
            print()
            history.append({"role": "assistant", "content": resp})
    except KeyboardInterrupt:
        print("\n(interrupted)")
    finally:
        utils.unload(llm)
        print("Cleaned up & exited.")


if __name__ == "__main__":
    main()
