"""Python 3.14-safe ITU-T G.711 u-law <-> PCM16 codec, resampling, and RMS VAD."""
from __future__ import annotations

import numpy as np

_ULAW_BIAS = 0x84
_ULAW_CLIP = 32635

# Precompute 256-entry u-law -> int16 lookup table (ITU-T G.711)
def _build_ulaw_decode_table() -> np.ndarray:
    table = np.zeros(256, dtype=np.int16)
    for idx in range(256):
        u = (~idx) & 0xFF
        sign = u & 0x80
        exponent = (u >> 4) & 0x07
        mantissa = u & 0x0F
        sample = ((mantissa << 3) + _ULAW_BIAS) << exponent
        sample -= _ULAW_BIAS
        table[idx] = -sample if sign else sample
    return table


_ULAW_DECODE_TABLE = _build_ulaw_decode_table()


def ulaw_to_pcm16(ulaw_bytes: bytes) -> bytes:
    """Decode 8-bit G.711 u-law bytes into little-endian 16-bit signed PCM."""
    if not ulaw_bytes:
        return b""
    arr = np.frombuffer(ulaw_bytes, dtype=np.uint8)
    pcm = _ULAW_DECODE_TABLE[arr]
    return pcm.astype("<i2", copy=False).tobytes()


def pcm16_to_ulaw(pcm_bytes: bytes) -> bytes:
    """Encode little-endian 16-bit signed PCM into 8-bit G.711 u-law bytes."""
    if not pcm_bytes:
        return b""
    samples = np.frombuffer(pcm_bytes, dtype="<i2").astype(np.int32)
    sign = np.where(samples < 0, 0x80, 0)
    magnitude = np.abs(samples)
    magnitude = np.minimum(magnitude, _ULAW_CLIP) + _ULAW_BIAS

    # Segment (exponent) from highest set bit in [7..14]
    exponent = np.zeros_like(magnitude)
    for exp in range(7, 0, -1):
        mask = (magnitude >= (1 << (exp + 7))) & (exponent == 0)
        exponent = np.where(mask, exp, exponent)

    mantissa = (magnitude >> (exponent + 3)) & 0x0F
    ulaw = (~(sign | (exponent << 4) | mantissa)) & 0xFF
    return ulaw.astype(np.uint8).tobytes()


def resample_pcm16(pcm_bytes: bytes, src_rate: int, dst_rate: int) -> bytes:
    """Resample little-endian 16-bit mono PCM between sample rates (e.g. 8k <-> 16k <-> 24k)."""
    if not pcm_bytes or src_rate == dst_rate:
        return pcm_bytes
    if src_rate <= 0 or dst_rate <= 0:
        raise ValueError("Sample rates must be positive")
    samples = np.frombuffer(pcm_bytes, dtype="<i2").astype(np.float32)
    n_in = len(samples)
    if n_in == 0:
        return b""
    n_out = max(1, int(round(n_in * (dst_rate / float(src_rate)))))
    x_old = np.linspace(0.0, 1.0, num=n_in, endpoint=False)
    x_new = np.linspace(0.0, 1.0, num=n_out, endpoint=False)
    resampled = np.interp(x_new, x_old, samples)
    return np.clip(np.round(resampled), -32768, 32767).astype("<i2").tobytes()


def compute_rms_energy(pcm_bytes: bytes) -> float:
    """Return normalized RMS energy in [0.0, 1.0] for little-endian 16-bit PCM."""
    if not pcm_bytes or len(pcm_bytes) < 2:
        return 0.0
    usable = len(pcm_bytes) - (len(pcm_bytes) % 2)
    samples = np.frombuffer(pcm_bytes[:usable], dtype="<i2").astype(np.float32) / 32768.0
    if len(samples) == 0:
        return 0.0
    return float(np.sqrt(np.mean(samples * samples)))


def is_speech_rms(pcm_bytes: bytes, threshold: float = 0.015) -> bool:
    """Simple RMS energy Voice Activity Detection check."""
    return compute_rms_energy(pcm_bytes) >= threshold
