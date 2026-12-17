# StudioAI Cloud-Connector Guide (Home Laptop + Cloud GPU)

Use this guide when running the **Control Center** on an everyday laptop (e.g., Dell with integrated graphics) while offloading heavy **ComfyUI** and **Hunyuan3D-2** GPU rendering to a pay-per-hour cloud pod (**RunPod** or **Vast.ai**).

---

## 1. Setup on Your Home Laptop (1-Time Prep)

1. **Install Ollama** from [ollama.com](https://ollama.com).
2. **Pull the lightweight 3B brain** (runs fast on CPU or entry-level laptops):
   ```powershell
   ollama pull qwen2.5:3b
   ```
3. **Create the custom uncensored Studio Architect model** from this repo:
   ```powershell
   cd StudioAI
   ollama create studio-architect -f guardrails/Modelfile.studio
   ```
   *(In the **Guardrail Architect** tab, you can set **Ollama Model** to either `qwen2.5:3b` or `studio-architect`.)*

---

## 2. Rent a Cheap Cloud GPU Only While Generating

1. Open **RunPod** or **Vast.ai** and rent an **RTX 3090 (24 GB VRAM)** or **RTX 4090 (24 GB VRAM)** (~$0.15–$0.35/hr).
2. Choose a PyTorch / ComfyUI template and expose HTTP ports **`8188`** (ComfyUI) and **`8080`** (Hunyuan3D-2 / SF3D).
3. On the cloud pod terminal, start the two heavy backends:
   ```bash
   # Terminal 1: ComfyUI (drop your Flux/SDXL .safetensors in models/checkpoints/)
   python main.py --listen 0.0.0.0 --port 8188 --enable-cors-header

   # Terminal 2: Hunyuan3D-2
   python api_server.py --host 0.0.0.0 --port 8080
   ```
4. Copy the pod's two HTTPS proxy URLs:
   - RunPod format: `https://<pod-id>-8188.proxy.runpod.net` and `https://<pod-id>-8080.proxy.runpod.net`
   - Vast.ai / SSH tunnel format: `https://...` or `http://127.0.0.1:8188` if using `ssh -L` port forwarding.

---

## 3. Connect Your Laptop to the Cloud GPU (1 Command)

Run the StudioAI One-Click Launcher on your Dell laptop, passing your cloud pod URLs:

```powershell
python scripts/launcher.py `
  --comfyui-url https://<pod-id>-8188.proxy.runpod.net `
  --mesh3d-url https://<pod-id>-8080.proxy.runpod.net
```

This automatically:
1. Sets `OLLAMA_ORIGINS=*` and starts `ollama serve` if it isn't running yet.
2. Saves your cloud pod URLs locally in `config/local.json` (gitignored—never pushed to GitHub).
3. Starts the StudioAI Guardrail Gateway (`http://127.0.0.1:8787`) and local UI (`http://127.0.0.1:8000`).
4. Opens the StudioAI Workbench in your browser.

> You can also update the **ComfyUI** and **3D Mesh** URLs anytime inside the **Backend Endpoints** card in `frontend/index.html` without restarting!

---

## 4. Stop Paying When You're Done

1. Press `Ctrl + C` in your laptop's `launcher.py` terminal.
2. **Stop / Terminate** your RunPod or Vast.ai pod immediately when you finish your session so idle GPU time costs `$0`.
