# StudioAI

Open-source local/cloud-hybrid Studio AI suite for **Chat & Prompt Enhancement**, **Concept Art Generation**, and **Meshy-style 3D Mesh Generation** — with **user-authored guardrails built from zero**.

## Why StudioAI?

Third-party hosted tools impose strict vendor filters that block creative character designs (for example, deep-V evening gowns or custom fantasy silhouettes). StudioAI replaces vendor guardrails with your own **3-tier studio constitution** (`guardrails/studio_constitution.json`):

1. **Tier 1 — Input Guardrails:** You define `blocked_terms` and `warn_terms` from zero (empty by default). Optional local Ollama prompt refinement preserves outfit, neckline, and silhouette details faithfully.
2. **Tier 2 — Process Guardrails:** Locks ComfyUI style prefixes/suffixes, negative prompts, checkpoints, resolution, steps, and CFG per profile (`character_unfiltered`, `concept_turnaround`, `prop_asset`).
3. **Tier 3 — Output Guardrails:** Validates `.png` and `.glb` binary headers and file size limits before returning assets to the frontend.

## Easy Step-by-Step Guide (How to Turn StudioAI On)

Want the super simple version? Read [`docs/CLOUD_CONNECTOR.md`](docs/CLOUD_CONNECTOR.md). Here are the steps:

### 1. First-Time Setup on Your Laptop (Install Ollama)
* Check if Ollama is still installed by opening **PowerShell** and running `ollama --version`.
* If it is missing, install it:
  * **Website way:** Go to `https://ollama.com/download`, click **Download for Windows**, open `OllamaSetup.exe`, and click **Install**.
  * **PowerShell way:** Run `winget install Ollama.Ollama`, then close and reopen PowerShell.
* In PowerShell, turn on local access and download the small `qwen2.5:3b` brain + custom helper:
  ```powershell
  setx OLLAMA_ORIGINS "*"
  ollama pull qwen2.5:3b
  cd StudioAI
  ollama create studio-architect -f guardrails/Modelfile.studio
  ```

### 2. Turn On Your Art & 3D Makers
* **If you have a strong gaming PC:** start **ComfyUI** (`python main.py --listen --enable-cors-header`) and **Hunyuan3D-2** (`python api_server.py --host 127.0.0.1 --port 8080 --enable_tex`).
* **If you have an everyday laptop (like a $700 Dell):** rent a cheap **RunPod** or **Vast.ai** computer, start ComfyUI + Hunyuan3D-2 there, and copy the two links it gives you.

### 3. Turn On StudioAI (One Command)
* In your `StudioAI` folder, run:
  ```powershell
  # All on one computer:
  python scripts/launcher.py

  # Or using a rented cloud computer:
  python scripts/launcher.py --comfyui-url YOUR_8188_LINK --mesh3d-url YOUR_8080_LINK
  ```
* Your browser opens at `http://127.0.0.1:8000` with green status dots at the top.
* **(Optional)** To use the online page at `https://ngrace14-dev.github.io/StudioAI/`, run `cloudflared tunnel --url http://127.0.0.1:8787`, copy the `https://` link it gives you, paste it in the top-right box on the web page, and click **Connect**.

### 4. Make Characters & Set Your Own Rules
* Open the **Guardrail Architect (From Zero)** tab to pick what rules, outfits, and styles you allow.
* Click **Save Guardrails to Gateway**.
* Go to **Prompt Sandbox & 3D Studio**, type your idea, and click **Preview Guardrails** -> **Generate Concept (.PNG)** -> **Generate 3D Mesh (.GLB)**.

### 5. How to Turn StudioAI Off
* Press **Ctrl + C** in your terminal window.
* If you rented a cloud computer on RunPod or Vast.ai, click **Stop** or **Terminate** right away so you do not get charged while you are not using it.

### Updating the Live GitHub Web Page
* After editing `frontend/index.html` and pushing to `main`, update the web page with:
  ```bash
  git subtree push --prefix frontend origin gh-pages
  ```

## Local Model Endpoints (`config/endpoints.json`)

| Feature | Engine | Default Local Endpoint | Output |
| :--- | :--- | :--- | :--- |
| Guardrail Gateway | `scripts/gateway.py` | `http://127.0.0.1:8787` | REST JSON / `.glb` |
| Chat & Prompting | Ollama (`qwen2.5:14b` / custom `.gguf`) | `http://127.0.0.1:11434/api/chat` | Streaming / JSON text |
| Concept Art / Images | ComfyUI (Flux.1 / SDXL) | `http://127.0.0.1:8188/prompt` | High-res `.png` |
| 3D Mesh Generation | Hunyuan3D-2 (or SF3D / TripoSR) | `http://127.0.0.1:8080/generate` | Textured `.glb` |

## Repository Structure

```text
StudioAI/
├── guardrails/
│   └── studio_constitution.json  # User-authored rules, profiles, & output limits
├── config/
│   └── endpoints.json            # Gateway + local/tunnel service URLs
├── workflows/
│   └── character_design.json     # ComfyUI API workflow template
├── scripts/
│   ├── refiner.py                # Tier 1/2/3 GuardrailEngine
│   └── gateway.py                # Local HTTP API Gateway (CORS-enabled)
├── frontend/
│   └── index.html                # Guardrail Architect UI + Three.js GLTFLoader viewport
├── tests/
│   └── test_guardrails.py        # Unit + live HTTP gateway tests
└── .gitignore                    # Blocks model weights (.safetensors, .gguf, etc.)
```

> **Important:** Never commit `.safetensors`, `.gguf`, or other model weight files. They are excluded in `.gitignore`.

