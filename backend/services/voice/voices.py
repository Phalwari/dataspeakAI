"""The voices an organization can pick for its AI voice agent.

The stored ``voice_configs.voice_name`` is an Edge-TTS name (it is what the zero-cost
cascaded engine speaks with). The realtime engines have their own voice sets, so each
catalog entry names the matching Gemini Live and Azure OpenAI Realtime voice. Every entry
maps to a *different* voice on every engine, so the choice is audible whichever engine
answers the call.
"""
from __future__ import annotations

from typing import Dict, List, Optional

VOICE_CATALOG: List[Dict[str, str]] = [
    {"id": "en-US-AriaNeural", "label": "Aria", "gender": "female", "description": "Warm and relaxed", "gemini": "Aoede", "azure": "coral"},
    {"id": "en-US-JennyNeural", "label": "Jenny", "gender": "female", "description": "Clear and confident", "gemini": "Kore", "azure": "shimmer"},
    {"id": "en-GB-SoniaNeural", "label": "Sonia", "gender": "female", "description": "Young and friendly", "gemini": "Leda", "azure": "sage"},
    {"id": "en-AU-NatashaNeural", "label": "Natasha", "gender": "female", "description": "Bright and upbeat", "gemini": "Zephyr", "azure": "alloy"},
    {"id": "en-US-GuyNeural", "label": "Guy", "gender": "male", "description": "Lively and upbeat", "gemini": "Puck", "azure": "echo"},
    {"id": "en-US-DavisNeural", "label": "Davis", "gender": "male", "description": "Calm and informative", "gemini": "Charon", "azure": "ash"},
    {"id": "en-GB-RyanNeural", "label": "Ryan", "gender": "male", "description": "Energetic and expressive", "gemini": "Fenrir", "azure": "verse"},
]

DEFAULT_VOICE_ID = "en-US-AriaNeural"

_BY_ID = {v["id"].lower(): v for v in VOICE_CATALOG}


def find_voice(voice_id: str) -> Optional[Dict[str, str]]:
    """The catalog entry for a stored voice name, or None."""
    return _BY_ID.get((voice_id or "").strip().lower())
