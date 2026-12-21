"""Single-source-of-truth honest model identity registry for RelayBench.

Design invariant:
    ZERO cross-version silent aliases. A requested model ID must resolve to its exact
    canonical provider/model identifier. Every evaluated leg records requested, resolved,
    and provider-returned model IDs alongside ``identity_verified``.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True, slots=True)
class ModelSpec:
    model_id: str
    display_name: str
    lab_family: str
    weight_class: str  # open_weights | proprietary
    license_tier: str
    capability_tier: str  # frontier | specialist | fast
    input_usd_per_1m: float
    output_usd_per_1m: float

    def to_dict(self) -> dict[str, Any]:
        return {
            "model_id": self.model_id,
            "display_name": self.display_name,
            "lab_family": self.lab_family,
            "weight_class": self.weight_class,
            "license_tier": self.license_tier,
            "capability_tier": self.capability_tier,
            "input_usd_per_1m": self.input_usd_per_1m,
            "output_usd_per_1m": self.output_usd_per_1m,
        }


MODEL_REGISTRY: tuple[ModelSpec, ...] = (
    ModelSpec("anthropic/claude-opus-4-6", "Claude Opus 4.6", "Anthropic", "proprietary", "Commercial", "frontier", 15.0, 75.0),
    ModelSpec("anthropic/claude-sonnet-4-6", "Claude Sonnet 4.6", "Anthropic", "proprietary", "Commercial", "frontier", 3.0, 15.0),
    ModelSpec("anthropic/claude-haiku-4-5", "Claude Haiku 4.5", "Anthropic", "proprietary", "Commercial", "fast", 0.8, 4.0),
    ModelSpec("openai/gpt-5.4", "GPT-5.4", "OpenAI", "proprietary", "Commercial", "frontier", 5.0, 20.0),
    ModelSpec("openai/gpt-5.4-mini", "GPT-5.4 Mini", "OpenAI", "proprietary", "Commercial", "fast", 0.6, 2.4),
    ModelSpec("google/gemini-2.5-pro", "Gemini 2.5 Pro", "Google", "proprietary", "Commercial", "frontier", 1.25, 10.0),
    ModelSpec("google/gemini-2.5-flash", "Gemini 2.5 Flash", "Google", "proprietary", "Commercial", "fast", 0.15, 0.6),
    ModelSpec("deepseek/deepseek-v3.2", "DeepSeek V3.2", "DeepSeek", "open_weights", "MIT", "frontier", 0.27, 1.1),
    ModelSpec("deepseek/deepseek-r1", "DeepSeek R1", "DeepSeek", "open_weights", "MIT", "frontier", 0.55, 2.19),
    ModelSpec("qwen/qwen3-coder", "Qwen3-Coder", "Qwen", "open_weights", "Apache-2.0", "specialist", 0.30, 1.2),
    ModelSpec("moonshotai/kimi-k2", "Kimi K2", "Moonshot", "open_weights", "Modified-MIT", "frontier", 0.60, 2.5),
    ModelSpec("z-ai/glm-4.5", "GLM-4.5", "Zhipu", "open_weights", "MIT", "specialist", 0.45, 1.8),
    ModelSpec("mistralai/devstral-medium", "Devstral Medium", "Mistral", "open_weights", "Apache-2.0", "specialist", 0.40, 2.0),
    ModelSpec("meta-llama/llama-4-maverick", "Llama 4 Maverick", "Meta", "open_weights", "Llama-4", "specialist", 0.20, 0.8),
)

_BY_ID: dict[str, ModelSpec] = {m.model_id: m for m in MODEL_REGISTRY}
_BY_NAME: dict[str, ModelSpec] = {m.display_name.lower(): m for m in MODEL_REGISTRY}


@dataclass(frozen=True, slots=True)
class LegModelIdentity:
    requested_model: str
    resolved_model: str
    returned_model: str | None
    driver: str
    identity_verified: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            "requested_model": self.requested_model,
            "resolved_model": self.resolved_model,
            "returned_model": self.returned_model,
            "driver": self.driver,
            "identity_verified": self.identity_verified,
        }


def resolve_model(model_ref: str, *, allow_unregistered_provider_slug: bool = False) -> ModelSpec:
    """Resolve an exact canonical model ID or display name. Never silently maps across versions."""
    cleaned = (model_ref or "").strip()
    if not cleaned:
        raise ValueError("Model reference cannot be empty.")
    if cleaned in _BY_ID:
        return _BY_ID[cleaned]
    if cleaned.lower() in _BY_NAME:
        return _BY_NAME[cleaned.lower()]
    if allow_unregistered_provider_slug and "/" in cleaned and len(cleaned.split("/")) == 2:
        lab = cleaned.split("/", 1)[0]
        return ModelSpec(
            model_id=cleaned,
            display_name=cleaned,
            lab_family=lab,
            weight_class="unknown",
            license_tier="Unknown",
            capability_tier="specialist",
            input_usd_per_1m=1.0,
            output_usd_per_1m=4.0,
        )
    raise ValueError(
        f"Unknown model {cleaned!r}. Cross-version silent aliasing is forbidden; "
        "use an exact canonical `provider/model` ID from `relaybench models`."
    )


def verify_leg_identity(
    *,
    requested_model: str,
    resolved_model: str,
    returned_model: str | None,
    driver: str,
) -> LegModelIdentity:
    """Confirm that the provider's returned model matches the resolved canonical model."""
    if driver in {"oracle", "nop"}:
        # Calibration drivers do not invoke a live LLM provider; identity_verified stays False.
        return LegModelIdentity(
            requested_model=requested_model,
            resolved_model=resolved_model,
            returned_model=None,
            driver=driver,
            identity_verified=False,
        )
    ret = (returned_model or "").strip() or None
    verified = bool(ret and ret == resolved_model)
    return LegModelIdentity(
        requested_model=requested_model,
        resolved_model=resolved_model,
        returned_model=ret,
        driver=driver,
        identity_verified=verified,
    )


def classify_chain(model_refs: Sequence[str]) -> dict[str, Any]:
    """Classify a model chain by canonical identities, lab diversity, and weight profile."""
    specs = [resolve_model(ref, allow_unregistered_provider_slug=True) for ref in model_refs]
    canonical_ids = [s.model_id for s in specs]
    labs = sorted({s.lab_family for s in specs})
    weights = {s.weight_class for s in specs}
    if weights == {"open_weights"}:
        weight_profile = "all_open_weights"
    elif weights == {"proprietary"}:
        weight_profile = "all_proprietary"
    elif "open_weights" in weights and "proprietary" in weights:
        weight_profile = "hybrid"
    else:
        weight_profile = "mixed_unknown"
    return {
        "canonical_chain": canonical_ids,
        "unique_models": len(set(canonical_ids)),
        "unique_labs": len(labs),
        "labs": labs,
        "is_cross_model": len(set(canonical_ids)) > 1,
        "is_cross_lab": len(labs) > 1,
        "weight_profile": weight_profile,
    }
