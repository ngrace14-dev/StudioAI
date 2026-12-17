# StudioAI

Open-source local/cloud-hybrid Studio AI suite for **Chat & Prompt Enhancement**, **Concept Art Generation**, and **Meshy-style 3D Mesh Generation** — with **user-authored guardrails built from zero**.

## Why StudioAI?

Third-party hosted tools impose strict vendor filters that block creative character designs (for example, deep-V evening gowns or custom fantasy silhouettes). StudioAI replaces vendor guardrails with your own **3-tier studio constitution** (`guardrails/studio_constitution.json`):

1. **Tier 1 — Input Guardrails:** You define `blocked_terms` and `warn_terms` from zero (empty by default). Optional local Ollama prompt refinement preserves outfit, neckline, and silhouette details faithfully.
2. **Tier 2 — Process Guardrails:** Locks ComfyUI style prefixes/suffixes, negative prompts, checkpoints, resolution, steps, and CFG per profile (`character_unfiltered`, `concept_turnaround`, `prop_asset`).
3. **Tier 3 — Output Guardrails:** Validates `.png` and `.glb` binary headers and file size limits before returning assets to the frontend.

## How to Activate & Turn On StudioAI

StudioAI works in two layers: **your AI engines + Gateway** (which run on your GPU machine or cloud pod) and **the Studio UI** (which runs locally or on GitHub Pages at `https://ngrace14-dev.github.io/StudioAI/`).

### Step 1: Turn On Your Local AI Engines (Optional per Feature)

You only need to start the engines you plan to use (the Gateway itself runs without them for guardrail editing & previewing):

1. **Ollama (Chat & Prompt Enhancement — port `11434`):**
   ```powershell
   # Windows PowerShell (allows browser/gateway CORS)
   setx OLLAMA_ORIGINS "*"
   ollama serve
   # In another terminal, pull/test your model:
   ollama run qwen2.5:14b
   ```
2. **ComfyUI (Concept Art `.png` — port `8188`):**
   ```bash
   cd ComfyUI
   python main.py --listen --enable-cors-header
   ```
   Make sure your checkpoint (e.g. `flux1-dev.safetensors` or your SDXL checkpoint) is inside `ComfyUI/models/checkpoints/` and any LoRAs are in `ComfyUI/models/loras/`.
3. **Hunyuan3D-2 / SF3D (3D `.glb` Mesh Generation — port `8080`):**
   ```bash
   cd Hunyuan3D-2
   python api_server.py --host 127.0.0.1 --port 8080
   ```

### Step 2: Turn On the StudioAI Guardrail Gateway (`http://127.0.0.1:8787`)

**Option 1 — One-Click Hybrid Launcher (Recommended):**
```bash
# Starts Ollama (with OLLAMA_ORIGINS=*), Gateway (:8787), and UI (:8000):
python scripts/launcher.py

# Or pass RunPod / Vast.ai cloud GPU URLs for ComfyUI & Hunyuan3D-2:
python scripts/launcher.py --comfyui-url https://<pod>-8188.proxy.runpod.net --mesh3d-url https://<pod>-8080.proxy.runpod.net
```
*(See [`docs/CLOUD_CONNECTOR.md`](docs/CLOUD_CONNECTOR.md) for the full everyday laptop + RunPod/Vast.ai setup using lightweight `qwen2.5:3b` and `guardrails/Modelfile.studio`.)*

**Option 2 — Gateway Only:**
```bash
python scripts/gateway.py
```

- You should see: `StudioAI Gateway listening on http://127.0.0.1:8787`
- Optional quick check: run `python -m unittest discover -s tests -v` to verify all Tier 1/2/3 guardrails and HTTP endpoints pass.

### Step 3: Open & Connect the Studio UI

Choose **Option A (Local Browser)** or **Option B (Live GitHub Pages)**:

#### Option A — Local Only (Fastest for Solo Work)
1. Start a local static server for `frontend/`:
   ```bash
   python -m http.server 8000 -d frontend
   ```
2. Open `http://127.0.0.1:8000` in your browser.
3. Keep the Gateway URL box at `http://127.0.0.1:8787` and click **Connect**.
4. The status dots at the top (**Gateway**, **Ollama**, **ComfyUI**, **3D Mesh**) will turn green for each running service.

#### Option B — Live GitHub Pages (`https://ngrace14-dev.github.io/StudioAI/`)
Because GitHub Pages serves over `https://`, browsers block plain `http://127.0.0.1:8787` requests (Mixed Content). Expose your local Gateway over HTTPS first:

1. Start a quick HTTPS tunnel (e.g. Cloudflare Tunnel):
   ```bash
   cloudflared tunnel --url http://127.0.0.1:8787
   ```
   *(Or use your Tailscale HTTPS hostname / RunPod HTTPS proxy URL.)*
2. Open **https://ngrace14-dev.github.io/StudioAI/**.
3. Paste the `https://....trycloudflare.com` URL into the Gateway input box at the top right and click **Connect**.

### Step 4: Activate & Customize Your Guardrails

1. Open the **Guardrail Architect (From Zero)** tab in the UI (or edit `guardrails/studio_constitution.json`).
2. Add or clear `blocked_terms`, edit the Ollama system prompt, and set each profile's `positive_prefix`, `positive_suffix`, `negative_prompt`, `Checkpoint`, `LoRA`, and sampler locks.
3. Click **Save Guardrails to Gateway**.
4. Switch back to **Prompt Sandbox & 3D Studio**, enter a prompt, and click **Preview Guardrails** → **Generate Concept (.PNG)** → **Generate 3D Mesh (.GLB)**.

### How to Turn Off StudioAI

- Press `Ctrl + C` in the `gateway.py` terminal (and in your `http.server`, `cloudflared`, ComfyUI, and Hunyuan3D-2 terminals) to shut everything down cleanly.

### Republishing Frontend Edits to GitHub Pages

After editing and committing `frontend/index.html` on `main`, publish it to the live GitHub Pages site (`gh-pages` branch) with:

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

