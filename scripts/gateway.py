"""StudioAI Local API Gateway.

Modly-inspired HTTP gateway that sits between frontend/index.html and your
local AI services (Ollama, ComfyUI, Hunyuan3D-2/SF3D), enforcing your
user-authored guardrails from zero.

Zero external dependencies — runs on Python 3.10+ standard library.
"""

from __future__ import annotations

import argparse
import base64
import json
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from concurrent.futures import ThreadPoolExecutor
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from refiner import (  # noqa: E402
    DEFAULT_CONSTITUTION_PATH,
    DEFAULT_WORKFLOW_PATH,
    GuardrailBlockedError,
    GuardrailEngine,
    GuardrailValidationError,
)

ROOT_DIR = SCRIPTS_DIR.parent
DEFAULT_ENDPOINTS_PATH = ROOT_DIR / "config" / "endpoints.json"
DEFAULT_LOCAL_ENDPOINTS_PATH = ROOT_DIR / "config" / "local.json"
DEFAULT_ASSETS_DIR = ROOT_DIR / "assets"


def list_history_assets(assets_dir: Path) -> list[dict[str, Any]]:
    if not assets_dir.exists():
        return []
    items: list[dict[str, Any]] = []
    for entry in assets_dir.iterdir():
        meta_path = entry / "meta.json"
        if entry.is_dir() and meta_path.exists():
            try:
                with meta_path.open("r", encoding="utf-8") as fh:
                    meta = json.load(fh)
                meta["has_image"] = (entry / "concept.png").exists()
                meta["has_glb"] = (entry / "mesh.glb").exists()
                items.append(meta)
            except Exception:
                continue
    items.sort(key=lambda x: x.get("created_at", 0), reverse=True)
    return items


def save_history_asset(
    assets_dir: Path,
    asset_id: str,
    meta_updates: dict[str, Any],
    png_bytes: bytes | None = None,
    glb_bytes: bytes | None = None,
) -> dict[str, Any]:
    target_dir = assets_dir / asset_id
    target_dir.mkdir(parents=True, exist_ok=True)
    meta_path = target_dir / "meta.json"
    meta: dict[str, Any] = {"id": asset_id, "created_at": time.time()}
    if meta_path.exists():
        try:
            with meta_path.open("r", encoding="utf-8") as fh:
                meta.update(json.load(fh))
        except Exception:
            pass
    meta.update(meta_updates)
    if png_bytes is not None:
        (target_dir / "concept.png").write_bytes(png_bytes)
    if glb_bytes is not None:
        (target_dir / "mesh.glb").write_bytes(glb_bytes)
    meta["has_image"] = (target_dir / "concept.png").exists()
    meta["has_glb"] = (target_dir / "mesh.glb").exists()
    with meta_path.open("w", encoding="utf-8") as fh:
        json.dump(meta, fh, indent=2)
    return meta


def load_endpoints(
    path: Path | str = DEFAULT_ENDPOINTS_PATH,
    local_path: Path | str | None = DEFAULT_LOCAL_ENDPOINTS_PATH,
) -> dict[str, Any]:
    cfg_path = Path(path)
    data: dict[str, Any] = {
        "gateway": {"host": "127.0.0.1", "port": 8787},
        "services": {
            "ollama": "http://127.0.0.1:11434",
            "comfyui": "http://127.0.0.1:8188",
            "mesh3d": "http://127.0.0.1:8080",
        },
        "cors": {"allow_origin": "*"},
    }
    if cfg_path.exists():
        with cfg_path.open("r", encoding="utf-8") as fh:
            loaded = json.load(fh)
        for key in ("gateway", "services", "cors"):
            if isinstance(loaded.get(key), dict):
                data[key].update(loaded[key])

    if local_path is not None:
        lp = Path(local_path)
        if lp.exists():
            with lp.open("r", encoding="utf-8") as fh:
                local_data = json.load(fh)
            for key in ("gateway", "services", "cors"):
                if isinstance(local_data.get(key), dict):
                    data[key].update(local_data[key])
    return data


def save_local_endpoints(
    services_updates: dict[str, str],
    local_path: Path | str = DEFAULT_LOCAL_ENDPOINTS_PATH,
) -> dict[str, Any]:
    lp = Path(local_path)
    current: dict[str, Any] = {}
    if lp.exists():
        with lp.open("r", encoding="utf-8") as fh:
            current = json.load(fh)
    services = current.setdefault("services", {})
    for key in ("ollama", "comfyui", "mesh3d"):
        val = services_updates.get(key)
        if val is not None and str(val).strip():
            services[key] = str(val).strip().rstrip("/")
    lp.parent.mkdir(parents=True, exist_ok=True)
    with lp.open("w", encoding="utf-8") as fh:
        json.dump(current, fh, indent=2)
        fh.write("\n")
    return current


def probe_service(url: str, timeout: float = 0.5) -> dict[str, Any]:
    try:
        req = urllib.request.Request(url, method="GET")
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return {"reachable": True, "status": resp.status, "url": url}
    except urllib.error.HTTPError as exc:
        return {"reachable": True, "status": exc.code, "url": url}
    except Exception as exc:
        return {"reachable": False, "error": str(exc), "url": url}


def make_handler(
    engine: GuardrailEngine,
    endpoints: dict[str, Any],
    assets_dir: Path = DEFAULT_ASSETS_DIR,
    local_endpoints_path: Path = DEFAULT_LOCAL_ENDPOINTS_PATH,
) -> type[BaseHTTPRequestHandler]:
    allow_origin = endpoints.get("cors", {}).get("allow_origin", "*")
    services = endpoints.get("services", {})

    class StudioGatewayHandler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
            sys.stderr.write(f"[StudioGateway] {self.address_string()} - {format % args}\n")

        def _send_cors_headers(self) -> None:
            self.send_header("Access-Control-Allow-Origin", allow_origin)
            self.send_header("Access-Control-Allow-Methods", "GET, POST, PUT, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", "Content-Type, Authorization")

        def _send_json(self, status: int, payload: Any) -> None:
            raw = json.dumps(payload, indent=2).encode("utf-8")
            self.send_response(status)
            self._send_cors_headers()
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def _send_bytes(
            self,
            status: int,
            content_type: str,
            data: bytes,
            extra_headers: dict[str, str] | None = None,
        ) -> None:
            self.send_response(status)
            self._send_cors_headers()
            self.send_header("Access-Control-Expose-Headers", "X-StudioAI-Asset-Id")
            if extra_headers:
                for k, v in extra_headers.items():
                    self.send_header(k, v)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def _read_json_body(self) -> dict[str, Any]:
            length = int(self.headers.get("Content-Length", "0"))
            if length <= 0:
                return {}
            raw = self.rfile.read(length)
            try:
                return json.loads(raw.decode("utf-8"))
            except json.JSONDecodeError as exc:
                raise GuardrailValidationError(f"Invalid JSON body: {exc}") from exc

        def do_OPTIONS(self) -> None:  # noqa: N802
            self.send_response(HTTPStatus.NO_CONTENT)
            self._send_cors_headers()
            self.send_header("Content-Length", "0")
            self.end_headers()

        def do_GET(self) -> None:  # noqa: N802
            path = urllib.parse.urlparse(self.path).path

            if path == "/health":
                ollama_url = services.get("ollama", "http://127.0.0.1:11434")
                comfy_url = services.get("comfyui", "http://127.0.0.1:8188")
                mesh_url = services.get("mesh3d", "http://127.0.0.1:8080")
                targets = {
                    "ollama": f"{ollama_url.rstrip('/')}/api/tags",
                    "comfyui": f"{comfy_url.rstrip('/')}/system_stats",
                    "mesh3d": mesh_url.rstrip("/"),
                }
                with ThreadPoolExecutor(max_workers=3) as pool:
                    futures = {name: pool.submit(probe_service, url) for name, url in targets.items()}
                    probed = {name: fut.result() for name, fut in futures.items()}
                self._send_json(
                    HTTPStatus.OK,
                    {
                        "status": "ok",
                        "policy_mode": engine.constitution.get("policy_mode", "studio_owned"),
                        "default_profile": engine.constitution.get("default_profile"),
                        "services": probed,
                    },
                )
                return

            if path == "/guardrails":
                self._send_json(HTTPStatus.OK, engine.load_constitution())
                return

            if path == "/endpoints":
                self._send_json(HTTPStatus.OK, {"services": services})
                return

            if path == "/history":
                self._send_json(HTTPStatus.OK, {"items": list_history_assets(assets_dir)})
                return

            if path.startswith("/history/"):
                parts = [p for p in path.split("/") if p]
                if len(parts) == 3 and parts[2] in ("image", "glb"):
                    asset_id = Path(parts[1]).name
                    file_name = "concept.png" if parts[2] == "image" else "mesh.glb"
                    file_path = assets_dir / asset_id / file_name
                    if not file_path.exists():
                        self._send_json(HTTPStatus.NOT_FOUND, {"error": "Asset file not found."})
                        return
                    ctype = "image/png" if parts[2] == "image" else "model/gltf-binary"
                    self._send_bytes(HTTPStatus.OK, ctype, file_path.read_bytes())
                    return

            self._send_json(HTTPStatus.NOT_FOUND, {"error": f"Unknown GET endpoint: {path}"})

        def do_PUT(self) -> None:  # noqa: N802
            path = urllib.parse.urlparse(self.path).path
            if path == "/endpoints":
                try:
                    body = self._read_json_body()
                    updates = body.get("services", body)
                    if not isinstance(updates, dict):
                        raise GuardrailValidationError("Expected object with service URLs.")
                    save_local_endpoints(updates, local_path=local_endpoints_path)
                    for key in ("ollama", "comfyui", "mesh3d"):
                        if key in updates and str(updates[key]).strip():
                            services[key] = str(updates[key]).strip().rstrip("/")
                    self._send_json(HTTPStatus.OK, {"saved": True, "services": services})
                except GuardrailValidationError as exc:
                    self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
                return

            if path != "/guardrails":
                self._send_json(HTTPStatus.NOT_FOUND, {"error": f"Unknown PUT endpoint: {path}"})
                return

            try:
                body = self._read_json_body()
                saved = engine.save_constitution(body)
                self._send_json(HTTPStatus.OK, {"saved": True, "constitution": saved})
            except GuardrailValidationError as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})

        def do_POST(self) -> None:  # noqa: N802
            path = urllib.parse.urlparse(self.path).path

            try:
                body = self._read_json_body()
            except GuardrailValidationError as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
                return

            if path == "/guardrails/preview":
                try:
                    refined = engine.refine_prompt(
                        prompt=body.get("prompt", ""),
                        profile_id=body.get("profile"),
                        extra_negative=body.get("extra_negative", ""),
                        use_ollama=bool(body.get("use_ollama", False)),
                        ollama_url=services.get("ollama", "http://127.0.0.1:11434"),
                        seed=body.get("seed"),
                        lora_name=body.get("lora_name"),
                        lora_strength=body.get("lora_strength"),
                    )
                    workflow = engine.build_comfy_workflow(refined)
                    self._send_json(
                        HTTPStatus.OK,
                        {"refined": refined.to_dict(), "workflow": workflow},
                    )
                except GuardrailBlockedError as exc:
                    self._send_json(
                        HTTPStatus.UNPROCESSABLE_ENTITY,
                        {"blocked": True, "matched_terms": exc.matched_terms, "error": str(exc)},
                    )
                except (GuardrailValidationError, FileNotFoundError) as exc:
                    self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
                return

            if path == "/chat":
                self._handle_chat(body)
                return

            if path == "/generate/image":
                self._handle_generate_image(body)
                return

            if path == "/generate/3d":
                self._handle_generate_3d(body)
                return

            self._send_json(HTTPStatus.NOT_FOUND, {"error": f"Unknown POST endpoint: {path}"})

        def _handle_chat(self, body: dict[str, Any]) -> None:
            messages = body.get("messages")
            if not messages or not isinstance(messages, list):
                prompt = str(body.get("prompt", "")).strip()
                if not prompt:
                    self._send_json(HTTPStatus.BAD_REQUEST, {"error": "Provide 'messages' or 'prompt'."})
                    return
                messages = [{"role": "user", "content": prompt}]

            last_user = next(
                (m.get("content", "") for m in reversed(messages) if m.get("role") == "user"),
                "",
            )
            try:
                warnings = engine.check_input(last_user)
            except GuardrailBlockedError as exc:
                self._send_json(
                    HTTPStatus.UNPROCESSABLE_ENTITY,
                    {"blocked": True, "matched_terms": exc.matched_terms, "error": str(exc)},
                )
                return
            except GuardrailValidationError as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
                return

            refiner_cfg = engine.constitution.get("prompt_refiner", {})
            model = body.get("model") or refiner_cfg.get("ollama_model", "qwen2.5:14b")
            system_prompt = refiner_cfg.get("system_prompt", "")
            ollama_url = services.get("ollama", "http://127.0.0.1:11434").rstrip("/")

            full_messages = []
            if system_prompt:
                full_messages.append({"role": "system", "content": system_prompt})
            full_messages.extend(messages)

            payload = json.dumps(
                {"model": model, "stream": False, "messages": full_messages}
            ).encode("utf-8")

            try:
                req = urllib.request.Request(
                    f"{ollama_url}/api/chat",
                    data=payload,
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with urllib.request.urlopen(req, timeout=60) as resp:
                    result = json.loads(resp.read().decode("utf-8"))
                result["studio_warnings"] = warnings
                self._send_json(HTTPStatus.OK, result)
            except Exception as exc:
                self._send_json(
                    HTTPStatus.BAD_GATEWAY,
                    {"error": f"Ollama unreachable at {ollama_url}: {exc}"},
                )


        def _handle_generate_image(self, body: dict[str, Any]) -> None:
            try:
                refined = engine.refine_prompt(
                    prompt=body.get("prompt", ""),
                    profile_id=body.get("profile"),
                    extra_negative=body.get("extra_negative", ""),
                    use_ollama=bool(body.get("use_ollama", False)),
                    ollama_url=services.get("ollama", "http://127.0.0.1:11434"),
                    seed=body.get("seed"),
                    lora_name=body.get("lora_name"),
                    lora_strength=body.get("lora_strength"),
                )
                workflow = engine.build_comfy_workflow(refined)
            except GuardrailBlockedError as exc:
                self._send_json(
                    HTTPStatus.UNPROCESSABLE_ENTITY,
                    {"blocked": True, "matched_terms": exc.matched_terms, "error": str(exc)},
                )
                return
            except (GuardrailValidationError, FileNotFoundError) as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
                return

            comfy_url = services.get("comfyui", "http://127.0.0.1:8188").rstrip("/")
            submit_payload = json.dumps(
                {"prompt": workflow, "client_id": str(uuid.uuid4())}
            ).encode("utf-8")

            try:
                req = urllib.request.Request(
                    f"{comfy_url}/prompt",
                    data=submit_payload,
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with urllib.request.urlopen(req, timeout=15) as resp:
                    queued = json.loads(resp.read().decode("utf-8"))
                prompt_id = queued["prompt_id"]
            except Exception as exc:
                self._send_json(
                    HTTPStatus.BAD_GATEWAY,
                    {
                        "error": f"ComfyUI unreachable at {comfy_url}: {exc}",
                        "refined": refined.to_dict(),
                    },
                )
                return

            deadline = time.monotonic() + float(body.get("timeout", 120))
            image_info: dict[str, Any] | None = None
            while time.monotonic() < deadline:
                try:
                    with urllib.request.urlopen(
                        f"{comfy_url}/history/{prompt_id}", timeout=10
                    ) as hist_resp:
                        history = json.loads(hist_resp.read().decode("utf-8"))
                    if prompt_id in history:
                        outputs = history[prompt_id].get("outputs", {})
                        for node_out in outputs.values():
                            images = node_out.get("images") or []
                            if images:
                                image_info = images[0]
                                break
                        if image_info:
                            break
                except Exception:
                    pass
                time.sleep(1.0)

            if not image_info:
                self._send_json(
                    HTTPStatus.GATEWAY_TIMEOUT,
                    {"error": f"Timed out waiting for ComfyUI prompt_id={prompt_id}"},
                )
                return

            query = urllib.parse.urlencode(
                {
                    "filename": image_info["filename"],
                    "subfolder": image_info.get("subfolder", ""),
                    "type": image_info.get("type", "output"),
                }
            )
            try:
                with urllib.request.urlopen(f"{comfy_url}/view?{query}", timeout=20) as img_resp:
                    png_bytes = img_resp.read()
                validation = engine.validate_png_bytes(png_bytes)
            except GuardrailValidationError as exc:
                self._send_json(HTTPStatus.UNPROCESSABLE_ENTITY, {"error": str(exc)})
                return
            except Exception as exc:
                self._send_json(
                    HTTPStatus.BAD_GATEWAY,
                    {"error": f"Failed fetching ComfyUI image: {exc}"},
                )
                return

            asset_id = str(body.get("asset_id") or f"asset_{int(time.time())}_{uuid.uuid4().hex[:6]}")
            save_history_asset(
                assets_dir,
                asset_id,
                {
                    "prompt": refined.original_prompt,
                    "positive_prompt": refined.positive_prompt,
                    "profile_id": refined.profile_id,
                    "filename": image_info["filename"],
                },
                png_bytes=png_bytes,
            )

            self._send_json(
                HTTPStatus.OK,
                {
                    "asset_id": asset_id,
                    "refined": refined.to_dict(),
                    "validation": validation,
                    "filename": image_info["filename"],
                    "image_base64": base64.b64encode(png_bytes).decode("ascii"),
                },
            )


        def _handle_generate_3d(self, body: dict[str, Any]) -> None:
            mesh_url = services.get("mesh3d", "http://127.0.0.1:8080").rstrip("/")
            prompt = str(body.get("prompt", "")).strip()
            image_b64 = body.get("image_base64") or body.get("image")

            if not prompt and not image_b64:
                self._send_json(
                    HTTPStatus.BAD_REQUEST,
                    {"error": "Provide 'image_base64' and/or 'prompt' for 3D generation."},
                )
                return

            if prompt:
                try:
                    engine.check_input(prompt)
                except GuardrailBlockedError as exc:
                    self._send_json(
                        HTTPStatus.UNPROCESSABLE_ENTITY,
                        {"blocked": True, "matched_terms": exc.matched_terms, "error": str(exc)},
                    )
                    return

            # Hunyuan3D-2 api_server.py expects 'image' (base64) or 'text', plus 'texture' & 'type'
            mesh_request: dict[str, Any] = {
                "texture": bool(body.get("texture", True)),
                "type": "glb",
            }
            if image_b64:
                mesh_request["image"] = image_b64
            if prompt:
                mesh_request["text"] = prompt
            forward_payload = json.dumps(mesh_request).encode("utf-8")

            try:
                req = urllib.request.Request(
                    f"{mesh_url}/generate",
                    data=forward_payload,
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with urllib.request.urlopen(req, timeout=240) as resp:
                    glb_bytes = resp.read()
                engine.validate_glb_bytes(glb_bytes)
                asset_id = str(body.get("asset_id") or f"asset_{int(time.time())}_{uuid.uuid4().hex[:6]}")
                save_history_asset(
                    assets_dir,
                    asset_id,
                    {
                        "prompt": prompt or "Image-to-3D",
                        "profile_id": body.get("profile") or engine.constitution.get("default_profile"),
                    },
                    glb_bytes=glb_bytes,
                )
                self._send_bytes(
                    HTTPStatus.OK,
                    "model/gltf-binary",
                    glb_bytes,
                    extra_headers={"X-StudioAI-Asset-Id": asset_id},
                )
            except GuardrailValidationError as exc:
                self._send_json(HTTPStatus.UNPROCESSABLE_ENTITY, {"error": str(exc)})
            except Exception as exc:
                self._send_json(
                    HTTPStatus.BAD_GATEWAY,
                    {"error": f"3D mesh server unreachable at {mesh_url}: {exc}"},
                )

    return StudioGatewayHandler


def create_server(
    host: str = "127.0.0.1",
    port: int = 8787,
    constitution_path: Path | str = DEFAULT_CONSTITUTION_PATH,
    workflow_path: Path | str = DEFAULT_WORKFLOW_PATH,
    endpoints_path: Path | str = DEFAULT_ENDPOINTS_PATH,
    assets_dir: Path | str = DEFAULT_ASSETS_DIR,
    local_endpoints_path: Path | str | None = DEFAULT_LOCAL_ENDPOINTS_PATH,
) -> ThreadingHTTPServer:
    endpoints = load_endpoints(endpoints_path, local_path=local_endpoints_path)
    engine = GuardrailEngine(
        constitution_path=constitution_path,
        workflow_path=workflow_path,
    )
    resolved_local = (
        Path(local_endpoints_path)
        if local_endpoints_path is not None
        else DEFAULT_LOCAL_ENDPOINTS_PATH
    )
    handler = make_handler(
        engine,
        endpoints,
        assets_dir=Path(assets_dir),
        local_endpoints_path=resolved_local,
    )
    return ThreadingHTTPServer((host, port), handler)


def main() -> None:
    endpoints = load_endpoints()
    gw = endpoints.get("gateway", {})

    parser = argparse.ArgumentParser(description="StudioAI Local Guardrail Gateway")
    parser.add_argument("--host", default=gw.get("host", "127.0.0.1"))
    parser.add_argument("--port", type=int, default=int(gw.get("port", 8787)))
    args = parser.parse_args()

    server = create_server(host=args.host, port=args.port)
    print(f"StudioAI Gateway listening on http://{args.host}:{args.port}")
    print("Press Ctrl+C to stop.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down StudioAI Gateway.")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()

