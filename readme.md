# Cross-Platform LLM Setup

This repository contains the configuration and logic to run **llama-cpp-python** with hardware acceleration on all Vulkan supported devices.

## 🚀 Quick Start

### Prerequisites

*   **Python 3.12+**
    *   Ensure Python is installed and added to your system PATH.
*   **C++ compiler** (llama-cpp-python is built from source)
    *   Windows: [Visual Studio Build Tools](https://visualstudio.microsoft.com/downloads/) with the **Desktop development with C++** workload.
    *   Linux: `build-essential` (or your distro's equivalent).
*   **Vulkan SDK** (Tested on 1.4.341.1)
    *   [Download here](https://vulkan.lunarg.com/sdk/home) if not installed. Verify your installation with:
    ```bash
    vulkaninfo --summary
    ```
    *   On Linux, check that all Vulkan build requirements (`vulkaninfo`, `glslc`, `libvulkan`, `vulkan-headers`, `spirv-headers`) are installed (works in `bash`, `zsh`, and `fish`):
    ```bash
    bash -c 'for c in "vulkaninfo:command -v vulkaninfo" "glslc:command -v glslc" "libvulkan:ldconfig -p | grep -q libvulkan.so" "vulkan-headers:test -f /usr/include/vulkan/vulkan.hpp -o -f ${VULKAN_SDK:-/none}/include/vulkan/vulkan.hpp" "spirv-headers:pkg-config --exists SPIRV-Headers || test -f /usr/share/cmake/SPIRV-Headers/SPIRV-HeadersConfig.cmake -o -f ${VULKAN_SDK:-/none}/include/spirv/unified1/spirv.hpp"; do n=${c%%:*}; eval "${c#*:}" >/dev/null 2>&1 && echo "✅ $n" || echo "❌ $n"; done'
    ```
    * Vulkan SDK required components:
      * The Vulkan SDK Core
      * GLM Headers.
      * SDL libraries and headers.
      * Volk header, source, and library.
      * Vulkan Memory Allocator header.
      * Vulkan tools, header and spirv headers
*   **CMake** (Tested on 4.3.2)
    *   [Download here](https://cmake.org/download/) if missing. Verify with:
    ```bash
    cmake --version
    ```
    *   Visual Studio's bundled CMake also works (it is available inside the Developer Prompt below).

### 1. Create and activate a virtual environment

Windows:
```powershell
python -m venv venv
venv\Scripts\activate
```
Linux:
```bash
python3 -m venv venv
source venv/bin/activate
```

### 2. Install llama-cpp-python with Vulkan

#### Windows 11
Open **"x64 Native Tools Command Prompt for VS 2022"** (so the compiler is on PATH), `cd` into the repo, activate the venv, then run in PowerShell:
```powershell
$env:CMAKE_ARGS="-DGGML_VULKAN=on -GNinja"; pip install llama-cpp-python --force-reinstall --upgrade --no-cache-dir --no-binary llama-cpp-python
```
`-GNinja` makes the build use Ninja, which compiles in parallel on all CPU cores. Install it with `pip install ninja` if `ninja --version` fails.

> **Path-length error?** If pip fails with `No such file or directory` on a very long path
> (`vendor/llama.cpp/tools/ui/...`), either enable Windows long paths or use a short temp directory:
> ```powershell
> mkdir C:\t; $env:TMP="C:\t"; $env:TEMP="C:\t"
> ```
> then re-run the install command.

<!--
Otherwise add location of VulkanSDK:
```powershell
$env:CMAKE_ARGS="-DGGML_VULKAN=on -DVulkan_SDK='C:\VulkanSDK\1.4.341.1' -DVulkan_INCLUDE_DIR='C:\VulkanSDK\1.4.341.1\Include' -DVulkan_LIBRARY='C:\VulkanSDK\1.4.341.1\Lib\vulkan-1.lib'"; pip install llama-cpp-python --force-reinstall --upgrade --no-cache-dir --no-binary llama-cpp-python
```
-->
---

#### 🐧 Linux (Ubuntu 24.04 and CachyOS)
Install Vulkan build dependencies if missing:
- **CachyOS / Arch:** `sudo pacman -S vulkan-headers spirv-headers shaderc vulkan-icd-loader vulkan-tools`
- **Ubuntu 24.04:** `sudo apt install libvulkan-dev spirv-headers glslc vulkan-tools`

Vulkan:
```bash
export CMAKE_ARGS="-DGGML_VULKAN=on"
pip install llama-cpp-python --force-reinstall --upgrade --no-cache-dir --no-binary llama-cpp-python
```
Vulkan, using ninja:
```bash
CMAKE_ARGS="-DGGML_VULKAN=on -GNinja" pip install llama-cpp-python --force-reinstall --upgrade --no-cache-dir --no-binary llama-cpp-python
```
CUDA (NVIDIA only), using ninja:
```bash
CMAKE_ARGS="-DGGML_CUDA=on -GNinja" pip install llama-cpp-python --force-reinstall --upgrade --no-cache-dir --no-binary llama-cpp-python
```

---

### 3. Install the remaining dependencies
```bash
pip install -r requirements.txt
```

### 4. Run

On first launch the scripts scan for devices (CPU and every Vulkan GPU) and cache them in `data/devices.json`. Delete that file to re-scan.

```bash
python chat.py     # interactive chat: pick a device and a model
python bench.py    # benchmark
```

Models are `.gguf` files in `models/` that are listed in `data/all_models.json` (matched by `quant` filename, with `valid: true`). The Supra model (`Supra-Router-51M-Q1_0.gguf`) is included by default, so you can check that everything works by running `python bench.py 0` (device `0` from the device list). It is a tiny router model, so its output is not meaningful chat; it only verifies the install. Download other GGUF models into `models/` to use them.

> **Windows:** if output is piped/redirected and Python crashes with `UnicodeEncodeError`, set `PYTHONUTF8=1`.
