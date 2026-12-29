"""Model backends for ScreenGuide.

``VisionPsy2Backend``
    The real thing: loads ``qvac/VisionPsy2-850M`` via Transformers and runs
    greedy, deterministic inference with the image placed BEFORE the question
    and ``enable_thinking=False`` (track-mandated call convention).

``MockPolicyBackend``
    A clearly-labelled test double that replays a scripted policy per run.
    It exists ONLY to validate the pipeline (fixtures -> executor -> verifier
    -> traces) offline and deterministically. Mock runs are stamped
    ``backend: "mock-policy"`` in every trace and NEVER count towards
    RESULTS.md submission numbers.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Optional, Protocol, Union

from PIL import Image

MODEL_ID = "qvac/VisionPsy2-850M"
DEFAULT_MAX_NEW_TOKENS = 160
DEFAULT_SEED = 1234

ImageLike = Union[Image.Image, bytes, str]


class Backend(Protocol):
    name: str
    needs_run_context: bool

    def infer(self, image: ImageLike, prompt: str, context: Optional[dict] = None) -> str: ...

    def describe(self) -> dict: ...


# --- device resolution ----------------------------------------------------------

def resolve_device(prefer: str = "auto") -> tuple[str, dict]:
    """Pick an execution device and describe it.

    ``auto`` uses CUDA only when the installed torch build actually contains
    kernels for the detected GPU (e.g. a Pascal card with a cu130 wheel does
    NOT qualify), otherwise falls back to CPU. This keeps runs reproducible
    across machines instead of crashing mid-inference.
    """
    info: dict[str, Any] = {"requested": prefer}
    if prefer != "auto":
        info.update({"device": prefer, "reason": "explicit"})
        return prefer, info
    try:
        import torch

        if torch.cuda.is_available():
            idx = torch.cuda.current_device()
            name = torch.cuda.get_device_name(idx)
            cc = ".".join(map(str, torch.cuda.get_device_capability(idx)))
            arch_list = torch.cuda.get_arch_list()
            if f"sm_{cc.replace('.', '')}" in arch_list:
                info.update({"device": "cuda", "gpu": name, "compute_capability": cc, "reason": "cuda-supported"})
                return "cuda", info
            info.update({"device": "cpu", "gpu": name, "compute_capability": cc,
                         "reason": f"torch build lacks kernels for sm_{cc.replace('.', '')}; supported: {arch_list}"})
            return "cpu", info
        info.update({"device": "cpu", "reason": "no cuda available"})
        return "cpu", info
    except Exception as exc:  # pragma: no cover - defensive
        info.update({"device": "cpu", "reason": f"probe failed: {exc}"})
        return "cpu", info


def _model_revision(model_id: str) -> Optional[str]:
    """Best-effort snapshot revision (commit sha) from the local HF cache."""
    try:
        cache = Path(os.environ.get("HF_HOME", Path.home() / ".cache" / "huggingface")) / "hub"
        folder = cache / ("models--" + model_id.replace("/", "--")) / "refs" / "main"
        if folder.exists():
            return folder.read_text().strip()
    except OSError:
        pass
    return None


# --- real backend ------------------------------------------------------------------

class VisionPsy2Backend:
    name = "visionpsy"
    needs_run_context = False

    def __init__(
        self,
        model_id: str = MODEL_ID,
        device: str = "auto",
        max_new_tokens: int = DEFAULT_MAX_NEW_TOKENS,
        seed: int = DEFAULT_SEED,
    ) -> None:
        import torch
        from transformers import AutoProcessor

        self.model_id = model_id
        self.max_new_tokens = max_new_tokens
        self.seed = seed
        self.device, self.device_info = resolve_device(device)

        torch.manual_seed(seed)
        self.processor = AutoProcessor.from_pretrained(model_id)
        from transformers import AutoModelForImageTextToText

        dtype = torch.float16 if self.device == "cuda" else torch.float32
        self.model = AutoModelForImageTextToText.from_pretrained(model_id, torch_dtype=dtype)
        self.model = self.model.to(self.device)
        self.model.eval()
        self.dtype = str(dtype).replace("torch.", "")
        self.torch_version = torch.__version__
        import transformers

        self.transformers_version = transformers.__version__
        self.revision = _model_revision(model_id)
        # Track convention: we always PASS enable_thinking=False. Whether the
        # chat template actually USES it varies by release; transformers 5.x
        # warns-and-ignores unknown template kwargs instead of raising. Record
        # the effective state honestly from the template source.
        self.enable_thinking_passed = False
        template = getattr(self.processor, "chat_template", None) or getattr(
            getattr(self.processor, "tokenizer", None), "chat_template", None
        )
        self.enable_thinking_effective = bool(template) and ("enable_thinking" in str(template))
        self.enable_thinking_note = (
            "enable_thinking=False passed to apply_chat_template"
            + ("" if self.enable_thinking_effective else " (ignored: template defines no enable_thinking variable)")
        )
        tok = getattr(self.processor, "tokenizer", self.processor)
        if getattr(tok, "pad_token_id", None) is None:
            tok.pad_token = tok.eos_token

    def _to_image(self, image: ImageLike) -> Image.Image:
        if isinstance(image, Image.Image):
            img = image
        elif isinstance(image, (bytes, bytearray)):
            import io

            img = Image.open(io.BytesIO(bytes(image)))
        else:
            img = Image.open(str(image))
        return img.convert("RGB")

    def infer(self, image: ImageLike, prompt: str, context: Optional[dict] = None) -> str:
        import torch

        img = self._to_image(image)
        # Track convention: IMAGE FIRST, question second.
        messages = [
            {
                "role": "user",
                "content": [
                    {"type": "image", "image": img},
                    {"type": "text", "text": prompt},
                ],
            }
        ]
        kwargs: dict[str, Any] = dict(
            add_generation_prompt=True,
            tokenize=True,
            return_dict=True,
            return_tensors="pt",
        )
        try:
            inputs = self.processor.apply_chat_template(messages, enable_thinking=False, **kwargs)
        except TypeError:
            # Hard-rejecting template: retry without the kwarg, record deviation.
            inputs = self.processor.apply_chat_template(messages, **kwargs)
            self.enable_thinking_note += " [TypeError: retried without kwarg]"
        if hasattr(inputs, "to"):
            inputs = inputs.to(self.device)
        else:
            inputs = {k: (v.to(self.device) if hasattr(v, "to") else v) for k, v in dict(inputs).items()}

        gen_kwargs: dict[str, Any] = dict(
            max_new_tokens=self.max_new_tokens,
            do_sample=False,  # greedy => deterministic
        )
        eos = getattr(getattr(self.processor, "tokenizer", self.processor), "eos_token_id", None)
        if eos is not None:
            gen_kwargs["pad_token_id"] = eos
        with torch.inference_mode():
            out = self.model.generate(**inputs, **gen_kwargs)
        in_len = inputs["input_ids"].shape[-1]
        text = self.processor.decode(out[0][in_len:], skip_special_tokens=True)
        return text.strip()

    def describe(self) -> dict:
        return {
            "id": self.model_id,
            "revision": self.revision,
            "device": self.device,
            "device_info": self.device_info,
            "dtype": self.dtype,
            "decoding": "greedy (do_sample=False)",
            "seed": self.seed,
            "max_new_tokens": self.max_new_tokens,
            "enable_thinking": self.enable_thinking_passed,
            "enable_thinking_effective": self.enable_thinking_effective,
            "enable_thinking_note": self.enable_thinking_note,
            "transformers": self.transformers_version,
            "torch": self.torch_version,
        }


# --- mock backend (pipeline validation ONLY) ----------------------------------------

class MockPolicyBackend:
    """Replays a scripted per-run policy. Clearly NOT the real model.

    Policies live in ``ui_fixtures/policies/<run_id>.json`` and contain the
    action sequence a perfect vision reader would emit for that fixture.
    Used by ``tests/selftest.py`` to prove the pipeline works end-to-end
    without GPU/model access. Mock output is stamped in traces.
    """

    name = "mock-policy"
    needs_run_context = True

    def __init__(self, policies_dir: str | Path = "ui_fixtures/policies") -> None:
        self.policies_dir = Path(policies_dir)
        self._queues: dict[str, list[dict]] = {}
        self._call_counts: dict[str, int] = {}

    def _policy_for(self, run_id: str) -> list[dict]:
        if run_id not in self._queues:
            path = self.policies_dir / f"{run_id}.json"
            data = json.loads(path.read_text())
            self._queues[run_id] = list(data["actions"])
        return self._queues[run_id]

    def reset(self, run_id: str) -> None:
        self._queues.pop(run_id, None)
        self._call_counts[run_id] = 0

    def infer(self, image: ImageLike, prompt: str, context: Optional[dict] = None) -> str:
        run_id = (context or {}).get("run_id", "unknown")
        self._call_counts[run_id] = self._call_counts.get(run_id, 0) + 1
        policy = self._policy_for(run_id)
        idx = min(self._call_counts[run_id] - 1, len(policy) - 1)
        action = policy[idx]
        # Emulate a chatty-but-compliant model: JSON with an extra field, so
        # the parser's balanced-block extraction + validation is exercised too.
        return json.dumps({"note": "mock-policy step", **action})

    def describe(self) -> dict:
        return {
            "id": "mock-policy (test double, NOT VisionPsy2)",
            "backend": self.name,
            "policies_dir": str(self.policies_dir),
            "note": "Pipeline-validation only; never counts towards RESULTS.md.",
        }


def get_backend(name: str = "visionpsy", **kwargs: Any) -> Backend:
    if name == "visionpsy":
        return VisionPsy2Backend(**kwargs)
    if name == "mock":
        return MockPolicyBackend(**kwargs)
    raise ValueError(f"unknown backend: {name!r} (use 'visionpsy' or 'mock')")