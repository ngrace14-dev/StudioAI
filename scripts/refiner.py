"""StudioAI Guardrail Engine (Tier 1: Input, Tier 2: Process, Tier 3: Output).

Zero external dependencies — runs on Python standard library.
Designed so the studio owner controls every rule, style injection,
parameter lock, and output check from zero.
"""

from __future__ import annotations

import copy
import json
import random
import re
import struct
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


ROOT_DIR = Path(__file__).resolve().parent.parent
DEFAULT_CONSTITUTION_PATH = ROOT_DIR / "guardrails" / "studio_constitution.json"
DEFAULT_WORKFLOW_PATH = ROOT_DIR / "workflows" / "character_design.json"

PNG_MAGIC = b"\x89PNG\r\n\x1a\n"
GLB_MAGIC = b"glTF"


class GuardrailBlockedError(ValueError):
    """Raised when a prompt violates an explicit studio-defined blocked term."""

    def __init__(self, matched_terms: list[str]) -> None:
        self.matched_terms = matched_terms
        super().__init__(
            f"Prompt blocked by studio input guardrail: {', '.join(matched_terms)}"
        )


class GuardrailValidationError(ValueError):
    """Raised when generated output or guardrail config fails validation."""


@dataclass
class RefinedPromptResult:
    original_prompt: str
    refined_core: str
    positive_prompt: str
    negative_prompt: str
    profile_id: str
    profile_label: str
    sampler_locks: dict[str, Any]
    warnings: list[str] = field(default_factory=list)
    ollama_used: bool = False
    fallback_reason: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "original_prompt": self.original_prompt,
            "refined_core": self.refined_core,
            "positive_prompt": self.positive_prompt,
            "negative_prompt": self.negative_prompt,
            "profile_id": self.profile_id,
            "profile_label": self.profile_label,
            "sampler_locks": self.sampler_locks,
            "warnings": self.warnings,
            "ollama_used": self.ollama_used,
            "fallback_reason": self.fallback_reason,
        }


class GuardrailEngine:
    """Loads studio_constitution.json and executes Input, Process, and Output guardrails."""

    def __init__(
        self,
        constitution_path: Path | str = DEFAULT_CONSTITUTION_PATH,
        workflow_path: Path | str = DEFAULT_WORKFLOW_PATH,
    ) -> None:
        self.constitution_path = Path(constitution_path)
        self.workflow_path = Path(workflow_path)
        self.constitution = self.load_constitution()

    def load_constitution(self) -> dict[str, Any]:
        if not self.constitution_path.exists():
            raise FileNotFoundError(
                f"Studio constitution not found: {self.constitution_path}"
            )
        with self.constitution_path.open("r", encoding="utf-8") as fh:
            data = json.load(fh)
        self._validate_constitution_shape(data)
        self.constitution = data
        return data

    def save_constitution(self, new_data: dict[str, Any]) -> dict[str, Any]:
        self._validate_constitution_shape(new_data)
        self.constitution_path.parent.mkdir(parents=True, exist_ok=True)
        with self.constitution_path.open("w", encoding="utf-8") as fh:
            json.dump(new_data, fh, indent=2)
            fh.write("\n")
        self.constitution = new_data
        return new_data

    @staticmethod
    def _validate_constitution_shape(data: dict[str, Any]) -> None:
        if not isinstance(data, dict):
            raise GuardrailValidationError("Constitution must be a JSON object.")
        if "profiles" not in data or not isinstance(data["profiles"], dict) or not data["profiles"]:
            raise GuardrailValidationError("Constitution must define at least one profile.")

    @staticmethod
    def _match_terms(text: str, terms: list[str]) -> list[str]:
        matched: list[str] = []
        for raw_term in terms:
            term = str(raw_term).strip()
            if not term:
                continue
            pattern = re.compile(rf"(?<!\w){re.escape(term)}(?!\w)", re.IGNORECASE)
            if pattern.search(text) or term.lower() in text.lower():
                matched.append(term)
        return matched

    # ------------------------------------------------------------------
    # Tier 1: Input Guardrails
    # ------------------------------------------------------------------
    def check_input(self, prompt: str) -> list[str]:
        """Checks prompt strictly against studio-defined blocked_terms and warn_terms."""
        cleaned = (prompt or "").strip()
        if not cleaned:
            raise GuardrailValidationError("Prompt cannot be empty.")

        input_rules = self.constitution.get("input_guardrails", {})
        blocked_terms = input_rules.get("blocked_terms", [])
        warn_terms = input_rules.get("warn_terms", [])

        matched_blocked = self._match_terms(cleaned, blocked_terms)
        if matched_blocked:
            raise GuardrailBlockedError(matched_blocked)

        return self._match_terms(cleaned, warn_terms)

    def _call_ollama_refiner(
        self, prompt: str, ollama_url: str, timeout: float = 20.0
    ) -> str:
        refiner_cfg = self.constitution.get("prompt_refiner", {})
        model = refiner_cfg.get("ollama_model", "qwen2.5:14b")
        system_prompt = refiner_cfg.get(
            "system_prompt",
            "Expand the prompt cleanly while preserving every clothing and silhouette detail.",
        )
        temperature = float(refiner_cfg.get("temperature", 0.4))

        payload = json.dumps(
            {
                "model": model,
                "stream": False,
                "options": {"temperature": temperature},
                "messages": [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": prompt},
                ],
            }
        ).encode("utf-8")

        req = urllib.request.Request(
            f"{ollama_url.rstrip('/')}/api/chat",
            data=payload,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = json.loads(resp.read().decode("utf-8"))
        content = body.get("message", {}).get("content", "").strip()
        if not content:
            raise RuntimeError("Ollama returned an empty response.")
        return content

    # ------------------------------------------------------------------
    # Tier 2: Process Guardrails (Prompt Assembly + Workflow Locking)
    # ------------------------------------------------------------------
    def refine_prompt(
        self,
        prompt: str,
        profile_id: str | None = None,
        extra_negative: str = "",
        use_ollama: bool = False,
        ollama_url: str = "http://127.0.0.1:11434",
        seed: int | None = None,
        lora_name: str | None = None,
        lora_strength: float | None = None,
    ) -> RefinedPromptResult:
        warnings = self.check_input(prompt)

        profiles = self.constitution.get("profiles", {})
        chosen_id = (
            profile_id
            or self.constitution.get("default_profile")
            or next(iter(profiles))
        )
        if chosen_id not in profiles:
            raise GuardrailValidationError(f"Unknown guardrail profile: {chosen_id}")

        profile = profiles[chosen_id]
        refined_core = prompt.strip()
        ollama_used = False
        fallback_reason: str | None = None

        if use_ollama:
            try:
                refined_core = self._call_ollama_refiner(
                    refined_core, ollama_url=ollama_url
                )
                ollama_used = True
            except (
                urllib.error.URLError,
                TimeoutError,
                OSError,
                RuntimeError,
                ValueError,
            ) as exc:
                fallback_reason = str(exc)

        parts = [
            profile.get("positive_prefix", "").strip(),
            refined_core,
            profile.get("positive_suffix", "").strip(),
        ]
        positive_prompt = ", ".join(p for p in parts if p)

        neg_parts = [
            profile.get("negative_prompt", "").strip(),
            (extra_negative or "").strip(),
        ]
        negative_prompt = ", ".join(p for p in neg_parts if p)

        locks = copy.deepcopy(profile.get("sampler_locks", {}))
        locks["seed"] = seed if seed is not None else random.randint(1, 2**31 - 1)
        if lora_name is not None:
            locks["lora_name"] = str(lora_name).strip()
        if lora_strength is not None:
            locks["lora_strength"] = float(lora_strength)

        return RefinedPromptResult(
            original_prompt=prompt.strip(),
            refined_core=refined_core,
            positive_prompt=positive_prompt,
            negative_prompt=negative_prompt,
            profile_id=chosen_id,
            profile_label=profile.get("label", chosen_id),
            sampler_locks=locks,
            warnings=warnings,
            ollama_used=ollama_used,
            fallback_reason=fallback_reason,
        )

    def build_comfy_workflow(self, refined: RefinedPromptResult) -> dict[str, Any]:
        if not self.workflow_path.exists():
            raise FileNotFoundError(f"Workflow template not found: {self.workflow_path}")

        with self.workflow_path.open("r", encoding="utf-8") as fh:
            workflow = json.load(fh)

        locks = refined.sampler_locks
        if "3" in workflow and "inputs" in workflow["3"]:
            k_inputs = workflow["3"]["inputs"]
            k_inputs["seed"] = int(locks.get("seed", 42))
            k_inputs["steps"] = int(locks.get("steps", k_inputs.get("steps", 24)))
            k_inputs["cfg"] = float(locks.get("cfg", k_inputs.get("cfg", 3.5)))
            if "sampler_name" in locks:
                k_inputs["sampler_name"] = locks["sampler_name"]
            if "scheduler" in locks:
                k_inputs["scheduler"] = locks["scheduler"]

        if "4" in workflow and "inputs" in workflow["4"] and "checkpoint" in locks:
            workflow["4"]["inputs"]["ckpt_name"] = locks["checkpoint"]

        if "5" in workflow and "inputs" in workflow["5"]:
            workflow["5"]["inputs"]["width"] = int(locks.get("width", 1024))
            workflow["5"]["inputs"]["height"] = int(locks.get("height", 1024))

        if "6" in workflow and "inputs" in workflow["6"]:
            workflow["6"]["inputs"]["text"] = refined.positive_prompt

        if "7" in workflow and "inputs" in workflow["7"]:
            workflow["7"]["inputs"]["text"] = refined.negative_prompt

        lora = str(locks.get("lora_name", "") or "").strip()
        if lora and lora.lower() != "none":
            strength = float(locks.get("lora_strength", 0.85))
            workflow["10"] = {
                "inputs": {
                    "lora_name": lora,
                    "strength_model": strength,
                    "strength_clip": strength,
                    "model": ["4", 0],
                    "clip": ["4", 1],
                },
                "class_type": "LoraLoader",
                "_meta": {"title": "Load LoRA"},
            }
            if "3" in workflow and "inputs" in workflow["3"]:
                workflow["3"]["inputs"]["model"] = ["10", 0]
            if "6" in workflow and "inputs" in workflow["6"]:
                workflow["6"]["inputs"]["clip"] = ["10", 1]
            if "7" in workflow and "inputs" in workflow["7"]:
                workflow["7"]["inputs"]["clip"] = ["10", 1]

        return workflow


    # ------------------------------------------------------------------
    # Tier 3: Output Guardrails
    # ------------------------------------------------------------------
    def validate_png_bytes(self, data: bytes) -> dict[str, Any]:
        rules = self.constitution.get("output_guardrails", {})
        min_bytes = int(rules.get("min_image_bytes", 1024))
        if len(data) < min_bytes:
            raise GuardrailValidationError(
                f"Generated image too small ({len(data)} bytes < {min_bytes} bytes)."
            )
        if rules.get("require_valid_png_header", True) and not data.startswith(PNG_MAGIC):
            raise GuardrailValidationError("Invalid PNG output: missing PNG magic header.")
        return {"valid": True, "format": "png", "bytes": len(data)}

    def validate_glb_bytes(self, data: bytes) -> dict[str, Any]:
        rules = self.constitution.get("output_guardrails", {})
        max_bytes = int(float(rules.get("max_glb_size_mb", 150)) * 1024 * 1024)
        if len(data) < 12:
            raise GuardrailValidationError(
                "Invalid GLB output: payload smaller than 12-byte header."
            )
        if len(data) > max_bytes:
            raise GuardrailValidationError(
                f"GLB exceeds studio limit ({len(data)} bytes > {max_bytes} bytes)."
            )
        if rules.get("require_valid_glb_header", True):
            magic, version, declared_length = struct.unpack("<4sII", data[:12])
            if magic != GLB_MAGIC:
                raise GuardrailValidationError("Invalid GLB output: missing 'glTF' header.")
            if version != 2:
                raise GuardrailValidationError(f"Unsupported GLB version: {version}.")
            if declared_length > len(data):
                raise GuardrailValidationError(
                    f"Truncated GLB payload (header says {declared_length} bytes, got {len(data)})."
                )
        return {"valid": True, "format": "glb", "bytes": len(data)}

