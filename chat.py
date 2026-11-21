import sys
import os
import questionary
import utils


def main():
    devices = utils.get_devices()
    models = utils.get_models()
    if not models:
        sys.exit(f"{utils.RED}No models found in {utils.MODELS_DIRECTORY}!{utils.RESET}")

    # 1. Device selection
    dev_idx = None
    if len(sys.argv) > 1:
        try:
            dev_idx = int(sys.argv[1])
        except ValueError:
            pass

    if dev_idx is None:
        choices = [f"{i} | {d['type']:<8} | {d['name']}" for i, d in enumerate(devices)]
        choice = questionary.select("Device:", choices=choices).ask()
        if not choice:
            sys.exit("Exited.")
        dev_idx = int(choice.split("|")[0])

    device = devices[dev_idx]
    os.environ["GGML_VK_VISIBLE_DEVICES"] = str(int(device["id"]) * (device["type"] == "Vulkan"))
    gpu_layers = -1 if device["type"] == "Vulkan" else 0

    # 2. Model selection
    mod_idx = None
    if len(sys.argv) > 2:
        try:
            mod_idx = int(sys.argv[2])
        except ValueError:
            pass

    if mod_idx is None:
        choices = [f"{i} | {m['name']}" for i, m in enumerate(models)]
        choice = questionary.select("Model:", choices=choices).ask()
        if not choice:
            sys.exit("Exited.")
        mod_idx = int(choice.split("|")[0])

    model = models[mod_idx]
    print(f"Loading {model['name']} on {device['name']}...")

    llm, formatter = utils.better_load(model, gpu_layers, temperature=0.7)
    history = [{"role": "system", "content": "You are a helpful assistant."}]

    print(f"{utils.GREEN}Ready. Type your message below (or '/exit' to quit):{utils.RESET}")
    try:
        while True:
            try:
                msg = input(f"\n{utils.GREEN}You:{utils.RESET} ").strip()
                if not msg:
                    continue
                if msg in ("/exit", "/quit"):
                    break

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
