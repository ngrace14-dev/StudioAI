# StudioAI

Open-source local/cloud-hybrid Studio AI suite for **Chat & Prompt Enhancement**, **Concept Art Generation**, and **Meshy-style 3D Mesh Generation** — with **user-authored guardrails built from zero**.

## Why StudioAI?

Third-party hosted tools impose strict vendor filters that block creative character designs (for example, deep-V evening gowns or custom fantasy silhouettes). StudioAI replaces vendor guardrails with your own **3-tier studio constitution** (`guardrails/studio_constitution.json`):

1. **Tier 1 — Input Guardrails:** You define `blocked_terms` and `warn_terms` from zero (empty by default). Optional local Ollama prompt refinement preserves outfit, neckline, and silhouette details faithfully.
2. **Tier 2 — Process Guardrails:** Locks ComfyUI style prefixes/suffixes, negative prompts, checkpoints, resolution, steps, and CFG per profile (`character_unfiltered`, `concept_turnaround`, `prop_asset`).
3. **Tier 3 — Output Guardrails:** Validates `.png` and `.glb` binary headers and file size limits before returning assets to the frontend.

## Quick Start (Zero External Python Dependencies)

1. **Run the test suite:**
   ```bash
   python -m unittest discover -s tests -v
   ```
2. **Start the StudioAI Guardrail Gateway (`http://127.0.0.1:8787`):**
   ```bash
   python scripts/gateway.py
   ```
3. **Open the Studio UI:**
   - **Live GitHub Pages URL:** `https://ngrace14-dev.github.io/StudioAI/` (served from the `gh-pages` branch; enter your HTTPS Cloudflare Tunnel / Tailscale URL in the Gateway box when connecting from HTTPS).
   - **Local Dev:** `python -m http.server 8000 -d frontend` and open `http://127.0.0.1:8000`.
   - **Republish Frontend to GitHub Pages:**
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

