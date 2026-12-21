"""
Speaker identification using SpeechBrain ECAPA-TDNN (PROJ-43).

The model is loaded once at startup on the TITAN X GPU. Per-turn: extract a
192-D embedding from WAV audio, then compute cosine similarity against every
stored sample of each user (PROJ-103: the samples of the current device if the
user has any, else all; score = mean of the best 3). The best user wins if it
clears the (per-device) threshold and the minimum margin to the runner-up.

All heavy computation (model inference) runs in the asyncio thread pool so
it does not block the event loop.
"""
from __future__ import annotations

import asyncio
import io
import logging
from dataclasses import dataclass
from typing import Optional

import numpy as np

from . import config

logger = logging.getLogger("alice-speech-gateway.speaker_id")

_classifier = None  # EncoderClassifier, set by load_model()


def _patch_torch_amp() -> None:
    """
    SpeechBrain 1.x calls torch.amp.custom_fwd(device_type='cuda', ...), an API
    introduced in PyTorch 2.4. PyTorch 2.3.x (last release with Maxwell CC 5.2
    kernels) only has torch.cuda.amp.custom_fwd which does not accept device_type.

    The shim below accepts and ignores device_type — this gateway is CUDA-only —
    and delegates to torch.cuda.amp.custom_fwd so SpeechBrain's AMP decorators
    resolve correctly at class-definition time.
    """
    import torch
    if hasattr(torch.amp, "custom_fwd"):
        return

    def _custom_fwd(fwd=None, *, device_type=None, cast_inputs=None):
        # device_type is only meaningful for non-CUDA backends; ignore it.
        if fwd is not None:
            # Used as bare decorator: @torch.amp.custom_fwd
            return torch.cuda.amp.custom_fwd(fwd)
        # Used with keyword args: @torch.amp.custom_fwd(device_type=..., cast_inputs=...)
        return torch.cuda.amp.custom_fwd(cast_inputs=cast_inputs)

    def _custom_bwd(bwd=None):
        if bwd is not None:
            return torch.cuda.amp.custom_bwd(bwd)
        return torch.cuda.amp.custom_bwd

    torch.amp.custom_fwd = _custom_fwd  # type: ignore[attr-defined]
    torch.amp.custom_bwd = _custom_bwd  # type: ignore[attr-defined]


def load_model(model_path: str, device: str = "cuda") -> None:
    """
    Load the ECAPA-TDNN model. Call once at gateway startup.

    model_path is the SpeechBrain savedir; the model weights are downloaded
    from HuggingFace Hub on first run (~85 MB) and cached there.
    """
    global _classifier
    try:
        _patch_torch_amp()
        from speechbrain.inference.speaker import EncoderClassifier
        # SpeechBrain requires an explicit device index ("cuda:0", not "cuda").
        sb_device = f"{device}:0" if device == "cuda" else device
        _classifier = EncoderClassifier.from_hparams(
            source="speechbrain/spkrec-ecapa-voxceleb",
            savedir=model_path,
            run_opts={"device": sb_device},
        )
        logger.info("Speaker-ID model loaded (device=%s, path=%s)", device, model_path)
    except Exception as exc:
        logger.error("Failed to load Speaker-ID model: %s — recognition disabled", exc)
        _classifier = None


def is_ready() -> bool:
    return _classifier is not None


def _extract_sync(wav_bytes: bytes) -> Optional[np.ndarray]:
    """Synchronous embedding extraction — runs in thread pool."""
    if _classifier is None:
        return None
    try:
        import soundfile as sf
        import torch
        import torchaudio

        # Use soundfile directly to avoid torchaudio's torchcodec backend dependency.
        data, sr = sf.read(io.BytesIO(wav_bytes), dtype="float32", always_2d=True)
        signal = torch.from_numpy(data.T)  # (channels, time)
        # Resample to 16 kHz (ECAPA-TDNN training rate)
        if sr != 16000:
            signal = torchaudio.functional.resample(signal, sr, 16000)
        # Mono
        if signal.shape[0] > 1:
            signal = signal.mean(0, keepdim=True)
        signal = signal.squeeze(0)  # (time,)
        with torch.no_grad():
            embedding = _classifier.encode_batch(signal.unsqueeze(0))  # (1, 1, D)
        return embedding.squeeze().cpu().numpy()  # (D,)
    except Exception as exc:
        logger.warning("Speaker-ID embedding failed: %s", exc)
        return None


async def extract_embedding(wav_bytes: bytes) -> Optional[np.ndarray]:
    """Async wrapper — offloads GPU inference to thread pool."""
    loop = asyncio.get_event_loop()
    return await loop.run_in_executor(None, _extract_sync, wav_bytes)


def _cosine(a: np.ndarray, b: np.ndarray) -> float:
    na, nb = float(np.linalg.norm(a)), float(np.linalg.norm(b))
    if na == 0.0 or nb == 0.0:
        return 0.0
    return float(np.dot(a, b) / (na * nb))


@dataclass(frozen=True)
class Decision:
    """Outcome of one speaker decision (PROJ-103). user_id is None → guest."""

    user_id: Optional[str]
    display_name: Optional[str]
    best_user: Optional[str]
    best_score: float
    second_user: Optional[str]
    second_score: Optional[float]
    margin: Optional[float]  # best - second, None with a single enrolled user
    threshold: float
    min_margin: float
    scope: str  # "device" | "all" — which samples the best user was compared with
    recognized: bool

    @property
    def confidence(self) -> float:
        return self.best_score


def user_score(
    query: np.ndarray, samples: list[dict], device_source: Optional[str]
) -> Optional[tuple[float, str]]:
    """
    Score of one user: mean of the best TOP_K similarities (all samples if
    fewer). Samples of the current device are used alone when the user has any
    (AK-12), otherwise all of them. Returns (score, scope) or None without samples.
    """
    own = [s for s in samples if device_source and s["source"] == device_source]
    scope = "device" if own else "all"
    used = own or samples
    if not used:
        return None
    sims = sorted((_cosine(query, np.array(s["embedding"])) for s in used), reverse=True)
    top = sims[: config.SPEAKER_TOP_K]
    return float(np.mean(top)), scope


def decide(
    query: np.ndarray,
    profiles: list[dict],
    device_source: Optional[str],
    threshold: float,
    min_margin: float,
) -> Decision:
    """
    PROJ-103 decision rule on a query embedding.

    profiles: [{"user_id", "display_name", "samples": [{"embedding", "source"}]}]
    Recognised only if the best user reaches `threshold` and beats the
    runner-up by at least `min_margin` (no margin check with a single user).
    """
    scored: list[tuple[float, str, str, str]] = []  # (score, user_id, name, scope)
    for profile in profiles:
        res = user_score(query, profile.get("samples") or [], device_source)
        if res is None:
            continue
        scored.append((res[0], profile["user_id"], profile.get("display_name") or profile["user_id"], res[1]))
    scored.sort(key=lambda t: t[0], reverse=True)

    if not scored:
        return Decision(None, None, None, 0.0, None, None, None, threshold, min_margin, "all", False)

    best = scored[0]
    second = scored[1] if len(scored) > 1 else None
    margin = best[0] - second[0] if second else None
    recognized = best[0] >= threshold and (margin is None or margin >= min_margin)
    return Decision(
        user_id=best[1] if recognized else None,
        display_name=best[2] if recognized else None,
        best_user=best[1],
        best_score=best[0],
        second_user=second[1] if second else None,
        second_score=second[0] if second else None,
        margin=margin,
        threshold=threshold,
        min_margin=min_margin,
        scope=best[3],
        recognized=recognized,
    )


async def identify_from_audio(
    wav_bytes: bytes,
    profiles: list[dict],
    device_source: Optional[str],
    threshold: float,
    min_margin: float,
) -> Optional[Decision]:
    """
    Extract the embedding from wav_bytes and decide who spoke (PROJ-103).

    Returns None when the model is unavailable, nobody is enrolled or the
    embedding failed — the caller treats that as a guest turn.
    """
    if not is_ready() or not profiles:
        return None
    embedding = await extract_embedding(wav_bytes)
    if embedding is None:
        return None
    return decide(embedding, profiles, device_source, threshold, min_margin)
