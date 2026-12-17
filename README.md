# StudioAI

Open-source local/cloud-hybrid Studio AI suite for **Chat & Prompt Enhancement**, **Concept Art Generation**, and **Meshy-style 3D Mesh Generation**.

## Architecture Overview

GitHub hosts the frontend UI (via GitHub Pages) and orchestration/configuration code, while heavy AI inference runs on your own GPU (local or rented pod) exposed over HTTPS via Cloudflare Tunnel or Tailscale:

| Feature | Engine | Default Local Endpoint | Output |
| :--- | :--- | :--- | :--- |
| Chat & Prompting | Ollama (`qwen2.5:14b` / custom `.gguf`) | `http://127.0.0.1:11434/api/chat` | Streaming text |
| Concept Art / Images | ComfyUI (Flux.1 / SDXL) | `http://127.0.0.1:8188/prompt` | High-res `.png` |
| 3D Mesh Generation | Hunyuan3D-2 (or SF3D / TripoSR) | `http://127.0.0.1:8080/generate` | Textured `.glb` |

## Repository Structure

```text
StudioAI/
├── frontend/     # Studio UI (index.html with Three.js GLTFLoader)
├── scripts/      # Python orchestration & launch scripts
├── workflows/    # ComfyUI workflow JSON exports
├── config/       # Endpoint & model configuration templates
├── .gitignore    # Blocks model weights (.safetensors, .gguf, etc.)
└── README.md
```

## Pushing to GitHub

1. Create a new empty repository named `StudioAI` on GitHub (do **not** initialize it with a README or `.gitignore`).
2. Link and push this local repository:
   ```bash
   git remote add origin https://github.com/<your-username>/StudioAI.git
   git branch -M main
   git push -u origin main
   ```
3. To host the frontend on GitHub Pages, place `index.html` inside `frontend/` (or configure GitHub Pages / Actions to deploy `frontend/`).

> **Important:** Never commit `.safetensors`, `.gguf`, or other model weight files. They are excluded in `.gitignore`.
