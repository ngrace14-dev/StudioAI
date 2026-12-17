"""StudioAI One-Click Hybrid Launcher.

Starts your local Ollama CORS session, optional custom Studio Architect model,
the StudioAI Guardrail Gateway (port 8787), and the local frontend server (port 8000),
while letting you pass remote RunPod / Vast.ai URLs for ComfyUI and Hunyuan3D-2.
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import time
import urllib.request
import webbrowser
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent
ROOT_DIR = SCRIPTS_DIR.parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from gateway import (  # noqa: E402
    DEFAULT_LOCAL_ENDPOINTS_PATH,
    load_endpoints,
    probe_service,
    save_local_endpoints,
)


def ensure_ollama(setup_model: bool = False, ollama_url: str = "http://127.0.0.1:11434") -> subprocess.Popen | None:
    os.environ["OLLAMA_ORIGINS"] = "*"
    status = probe_service(f"{ollama_url.rstrip('/')}/api/tags", timeout=0.6)
    proc: subprocess.Popen | None = None

    if not status.get("reachable"):
        ollama_bin = shutil.which("ollama")
        if ollama_bin:
            print("[Launcher] Starting `ollama serve` with OLLAMA_ORIGINS=* ...")
            proc = subprocess.Popen(
                [ollama_bin, "serve"],
                env=os.environ.copy(),
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            for _ in range(15):
                if probe_service(f"{ollama_url.rstrip('/')}/api/tags", timeout=0.5).get("reachable"):
                    break
                time.sleep(0.5)
        else:
            print("[Launcher] Ollama CLI not found in PATH — continuing without local Ollama.")
            return None
    else:
        print(f"[Launcher] Ollama already running at {ollama_url}")

    if setup_model:
        ollama_bin = shutil.which("ollama")
        modelfile = ROOT_DIR / "guardrails" / "Modelfile.studio"
        if ollama_bin and modelfile.exists():
            print("[Launcher] Building custom `studio-architect` model in Ollama...")
            subprocess.run(
                [ollama_bin, "create", "studio-architect", "-f", str(modelfile)],
                check=False,
            )
    return proc


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="StudioAI One-Click Hybrid Launcher")
    parser.add_argument("--gateway-port", type=int, default=8787)
    parser.add_argument("--ui-port", type=int, default=8000)
    parser.add_argument("--ollama-url", default=None, help="Override Ollama endpoint URL")
    parser.add_argument("--comfyui-url", default=None, help="Cloud RunPod/Vast.ai or local ComfyUI URL")
    parser.add_argument("--mesh3d-url", default=None, help="Cloud RunPod/Vast.ai or local Hunyuan3D-2 URL")
    parser.add_argument("--setup-ollama", action="store_true", help="Create `studio-architect` from Modelfile.studio")
    parser.add_argument("--no-browser", action="store_true", help="Do not auto-open browser tab")
    return parser


def main() -> None:
    args = build_parser().parse_args()

    updates = {
        "ollama": args.ollama_url,
        "comfyui": args.comfyui_url,
        "mesh3d": args.mesh3d_url,
    }
    if any(v is not None for v in updates.values()):
        save_local_endpoints(updates, local_path=DEFAULT_LOCAL_ENDPOINTS_PATH)
        print(f"[Launcher] Saved endpoint overrides to {DEFAULT_LOCAL_ENDPOINTS_PATH}")

    endpoints = load_endpoints()
    ollama_url = endpoints["services"].get("ollama", "http://127.0.0.1:11434")

    procs: list[subprocess.Popen] = []
    try:
        ollama_proc = ensure_ollama(setup_model=args.setup_ollama, ollama_url=ollama_url)
        if ollama_proc:
            procs.append(ollama_proc)

        gw_proc = subprocess.Popen(
            [sys.executable, str(SCRIPTS_DIR / "gateway.py"), "--port", str(args.gateway_port)],
            cwd=str(ROOT_DIR),
        )
        procs.append(gw_proc)

        ui_proc = subprocess.Popen(
            [sys.executable, "-m", "http.server", str(args.ui_port), "-d", str(ROOT_DIR / "frontend")],
            cwd=str(ROOT_DIR),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        procs.append(ui_proc)

        # Wait briefly for gateway readiness
        gw_health = f"http://127.0.0.1:{args.gateway_port}/health"
        for _ in range(15):
            try:
                with urllib.request.urlopen(gw_health, timeout=0.5):
                    break
            except Exception:
                time.sleep(0.25)

        ui_url = f"http://127.0.0.1:{args.ui_port}"
        print(f"\nStudioAI is ACTIVE:")
        print(f"  UI:       {ui_url}")
        print(f"  Gateway:  http://127.0.0.1:{args.gateway_port}")
        print(f"  Ollama:   {endpoints['services']['ollama']}")
        print(f"  ComfyUI:  {endpoints['services']['comfyui']}")
        print(f"  3D Mesh:  {endpoints['services']['mesh3d']}")
        print("\nPress Ctrl+C to stop StudioAI.")

        if not args.no_browser:
            webbrowser.open(ui_url)

        gw_proc.wait()
    except KeyboardInterrupt:
        print("\n[Launcher] Shutting down StudioAI...")
    finally:
        for p in procs:
            if p.poll() is None:
                p.terminate()


if __name__ == "__main__":
    main()
