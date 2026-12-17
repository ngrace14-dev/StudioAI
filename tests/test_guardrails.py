"""Unit and HTTP integration tests for StudioAI Guardrails & Gateway."""

from __future__ import annotations

import json
import shutil
import struct
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = ROOT_DIR / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from gateway import create_server, load_endpoints, save_history_asset  # noqa: E402
from launcher import build_parser  # noqa: E402
from refiner import (  # noqa: E402
    DEFAULT_CONSTITUTION_PATH,
    DEFAULT_WORKFLOW_PATH,
    PNG_MAGIC,
    GuardrailBlockedError,
    GuardrailEngine,
    GuardrailValidationError,
)


def make_fake_glb(payload_bytes: int = 32) -> bytes:
    body = b"\x00" * payload_bytes
    total_len = 12 + len(body)
    header = struct.pack("<4sII", b"glTF", 2, total_len)
    return header + body


class TestGuardrailEngine(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        self.constitution_copy = self.tmp / "studio_constitution.json"
        shutil.copy2(DEFAULT_CONSTITUTION_PATH, self.constitution_copy)
        self.engine = GuardrailEngine(
            constitution_path=self.constitution_copy,
            workflow_path=DEFAULT_WORKFLOW_PATH,
        )

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_deep_v_costume_preserved_without_vendor_censorship(self) -> None:
        prompt = "fantasy sorceress wearing a dramatic deep-V velvet dress with gold embroidery"
        refined = self.engine.refine_prompt(prompt, profile_id="character_unfiltered", seed=12345)

        self.assertIn("deep-V velvet dress", refined.positive_prompt)
        self.assertIn("full body standing A-pose", refined.positive_prompt)
        self.assertEqual(refined.sampler_locks["seed"], 12345)
        self.assertEqual(refined.sampler_locks["width"], 1024)

    def test_user_authored_blocked_terms_enforce_studio_rules(self) -> None:
        data = self.engine.load_constitution()
        data["input_guardrails"]["blocked_terms"] = ["forbidden_brand"]
        self.engine.save_constitution(data)

        with self.assertRaises(GuardrailBlockedError) as ctx:
            self.engine.refine_prompt("character wearing forbidden_brand armor")
        self.assertEqual(ctx.exception.matched_terms, ["forbidden_brand"])

    def test_comfy_workflow_patching(self) -> None:
        refined = self.engine.refine_prompt(
            "armored knight in deep-V surcoat",
            profile_id="concept_turnaround",
            seed=99,
        )
        workflow = self.engine.build_comfy_workflow(refined)

        self.assertEqual(workflow["3"]["inputs"]["seed"], 99)
        self.assertEqual(workflow["5"]["inputs"]["width"], 1344)
        self.assertEqual(workflow["5"]["inputs"]["height"], 768)
        self.assertIn("deep-V surcoat", workflow["6"]["inputs"]["text"])
        self.assertEqual(workflow["7"]["inputs"]["text"], refined.negative_prompt)
        self.assertNotIn("10", workflow)

    def test_comfy_workflow_lora_injection(self) -> None:
        refined = self.engine.refine_prompt(
            "queen in deep-V gown",
            lora_name="studio_fashion_v1.safetensors",
            lora_strength=0.75,
            seed=11,
        )
        workflow = self.engine.build_comfy_workflow(refined)
        self.assertIn("10", workflow)
        self.assertEqual(workflow["10"]["class_type"], "LoraLoader")
        self.assertEqual(workflow["10"]["inputs"]["lora_name"], "studio_fashion_v1.safetensors")
        self.assertEqual(workflow["10"]["inputs"]["strength_model"], 0.75)
        self.assertEqual(workflow["3"]["inputs"]["model"], ["10", 0])
        self.assertEqual(workflow["6"]["inputs"]["clip"], ["10", 1])

    def test_output_guardrails_png_and_glb(self) -> None:
        valid_png = PNG_MAGIC + (b"\x00" * 2048)
        res_png = self.engine.validate_png_bytes(valid_png)
        self.assertTrue(res_png["valid"])

        with self.assertRaises(GuardrailValidationError):
            self.engine.validate_png_bytes(b"NOT_A_PNG" + (b"\x00" * 2048))

        valid_glb = make_fake_glb(64)
        res_glb = self.engine.validate_glb_bytes(valid_glb)
        self.assertTrue(res_glb["valid"])

        with self.assertRaises(GuardrailValidationError):
            self.engine.validate_glb_bytes(b"BAD!" + (b"\x00" * 32))


class TestGatewayHTTP(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        self.constitution_copy = self.tmp / "studio_constitution.json"
        self.assets_dir = self.tmp / "assets"
        self.local_endpoints = self.tmp / "local.json"
        shutil.copy2(DEFAULT_CONSTITUTION_PATH, self.constitution_copy)
        self.server = create_server(
            host="127.0.0.1",
            port=0,
            constitution_path=self.constitution_copy,
            workflow_path=DEFAULT_WORKFLOW_PATH,
            assets_dir=self.assets_dir,
            local_endpoints_path=self.local_endpoints,
        )
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _req(self, method: str, path: str, body: dict | None = None) -> tuple[int, dict]:
        data = json.dumps(body).encode("utf-8") if body is not None else None
        req = urllib.request.Request(
            f"http://127.0.0.1:{self.port}{path}",
            data=data,
            headers={"Content-Type": "application/json"},
            method=method,
        )
        try:
            with urllib.request.urlopen(req, timeout=5) as resp:
                return resp.status, json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            try:
                return exc.code, json.loads(exc.read().decode("utf-8"))
            finally:
                exc.close()

    def test_health_and_guardrail_roundtrip(self) -> None:
        status, health = self._req("GET", "/health")
        self.assertEqual(status, 200)
        self.assertEqual(health["status"], "ok")
        self.assertEqual(health["policy_mode"], "studio_owned")

        status, cfg = self._req("GET", "/guardrails")
        self.assertEqual(status, 200)
        cfg["input_guardrails"]["blocked_terms"] = ["watermark_logo"]

        status, saved = self._req("PUT", "/guardrails", cfg)
        self.assertEqual(status, 200)
        self.assertTrue(saved["saved"])

        status, ok_prev = self._req(
            "POST",
            "/guardrails/preview",
            {"prompt": "queen in deep-V crimson gown", "seed": 7},
        )
        self.assertEqual(status, 200)
        self.assertIn("deep-V crimson gown", ok_prev["refined"]["positive_prompt"])

        status, blocked = self._req(
            "POST",
            "/guardrails/preview",
            {"prompt": "queen with watermark_logo"},
        )
        self.assertEqual(status, 422)
        self.assertTrue(blocked["blocked"])

    def test_asset_history_endpoints(self) -> None:
        fake_png = PNG_MAGIC + (b"\x01" * 1200)
        fake_glb = make_fake_glb(40)
        save_history_asset(
            self.assets_dir,
            "asset_test_01",
            {"prompt": "deep-V velvet gown", "profile_id": "character_unfiltered"},
            png_bytes=fake_png,
            glb_bytes=fake_glb,
        )

        status, hist = self._req("GET", "/history")
        self.assertEqual(status, 200)
        self.assertEqual(len(hist["items"]), 1)
        self.assertEqual(hist["items"][0]["id"], "asset_test_01")
        self.assertTrue(hist["items"][0]["has_image"])
        self.assertTrue(hist["items"][0]["has_glb"])

        with urllib.request.urlopen(
            f"http://127.0.0.1:{self.port}/history/asset_test_01/glb", timeout=5
        ) as resp:
            self.assertEqual(resp.status, 200)
            self.assertEqual(resp.read(), fake_glb)

    def test_endpoints_and_launcher_parser(self) -> None:
        status, eps = self._req("GET", "/endpoints")
        self.assertEqual(status, 200)
        self.assertIn("comfyui", eps["services"])

        status, updated = self._req(
            "PUT",
            "/endpoints",
            {"services": {"comfyui": "https://pod-8188.proxy.runpod.net/"}},
        )
        self.assertEqual(status, 200)
        self.assertEqual(
            updated["services"]["comfyui"],
            "https://pod-8188.proxy.runpod.net",
        )
        merged = load_endpoints(local_path=self.local_endpoints)
        self.assertEqual(
            merged["services"]["comfyui"],
            "https://pod-8188.proxy.runpod.net",
        )

        parsed = build_parser().parse_args(
            ["--setup-ollama", "--no-browser", "--comfyui-url", "https://example.com"]
        )
        self.assertTrue(parsed.setup_ollama)
        self.assertTrue(parsed.no_browser)
        self.assertEqual(parsed.comfyui_url, "https://example.com")

    def test_hunyuan3d_payload_contract(self) -> None:
        from http.server import BaseHTTPRequestHandler, HTTPServer

        captured: dict = {}
        fake_glb = make_fake_glb(48)

        class MockMesh3D(BaseHTTPRequestHandler):
            def log_message(self, *args):
                return

            def do_POST(self):
                length = int(self.headers.get("Content-Length", "0"))
                captured["body"] = json.loads(self.rfile.read(length).decode("utf-8"))
                self.send_response(200)
                self.send_header("Content-Type", "model/gltf-binary")
                self.send_header("Content-Length", str(len(fake_glb)))
                self.end_headers()
                self.wfile.write(fake_glb)

        mock_mesh = HTTPServer(("127.0.0.1", 0), MockMesh3D)
        mock_port = mock_mesh.server_address[1]
        t = threading.Thread(target=mock_mesh.serve_forever, daemon=True)
        t.start()
        try:
            self._req("PUT", "/endpoints", {"services": {"mesh3d": f"http://127.0.0.1:{mock_port}"}})
            req = urllib.request.Request(
                f"http://127.0.0.1:{self.port}/generate/3d",
                data=json.dumps({"prompt": "deep-V dress", "image_base64": "AAAA", "texture": True}).encode(),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=5) as resp:
                self.assertEqual(resp.status, 200)
                self.assertEqual(resp.read(), fake_glb)
            self.assertEqual(captured["body"]["image"], "AAAA")
            self.assertEqual(captured["body"]["type"], "glb")
            self.assertTrue(captured["body"]["texture"])
        finally:
            mock_mesh.shutdown()
            mock_mesh.server_close()


if __name__ == "__main__":
    unittest.main()

