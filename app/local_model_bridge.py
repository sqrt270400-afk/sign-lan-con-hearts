"""Bridge from the six API service ids to the shipped local model files.

The trained models live in ``model/`` next to the bundle root.  Importing this
module is cheap (no torch import); the runtime module is loaded on first call.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path
from typing import Any, Dict

from app.config_manager import get_bundle_root

SERVICE_MODEL_FILES = {
    "sign_nmf_translator": "sign_nmf_translator.pt",
    "medical_gov_gloss_engine": "medical_gov_gloss_engine.pt",
    "anti_hallucination_auditor": "anti_hallucination_auditor.pt",
    "triage_policy_copilot": "triage_policy_copilot.pt",
    "dialect_fewshot_adapter": "dialect_fewshot_adapter.pt",
    "privacy_pia_compliance_ai": "privacy_pia_compliance_ai.pt",
}

_runtime_module = None


def model_dir() -> Path:
    return get_bundle_root() / "model"


def local_model_name(service_id: str) -> str:
    return SERVICE_MODEL_FILES.get(service_id, "")


def is_local_model_available(service_id: str) -> bool:
    name = local_model_name(service_id)
    return bool(name) and (model_dir() / name).is_file()


def _get_runtime():
    global _runtime_module
    if _runtime_module is None:
        path = model_dir() / "model_runtime.py"
        spec = importlib.util.spec_from_file_location("sign_lan_model_runtime", str(path))
        if spec is None or spec.loader is None:
            raise ImportError(f"model runtime not found: {path}")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        _runtime_module = module
    return _runtime_module


def predict_local_model(service_id: str, payload: Dict[str, Any]) -> Dict[str, Any]:
    """Run one of the six text-service checkpoints on a request payload."""
    return _get_runtime().predict(service_id, payload)
