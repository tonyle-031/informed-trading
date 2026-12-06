"""Optional ElevenLabs voice narrator.

Set ELEVENLABS_API_KEY in .env (free key at elevenlabs.io). Without a key, the
narrator quietly does nothing and the game works as before.

Every clip is cached in data/audio/ by its text, so a line is only generated once.
For a live demo, play the demo run once beforehand: the second run is instant and
needs no network.
"""

import hashlib
import os

import requests
from dotenv import load_dotenv

load_dotenv()

API_URL = "https://api.elevenlabs.io/v1/text-to-speech/{voice_id}"
DEFAULT_VOICE = "RaFzMbMIfqBcIurH6XF9"  # Tristan's pick from the educational voice library.
# Override with ELEVENLABS_VOICE_ID in .env (browse: elevenlabs.io/app/voice-library?use_cases=informative_educational)
MODEL_ID = os.getenv("ELEVENLABS_MODEL_ID", "eleven_flash_v2_5")  # fast, low-latency model
CACHE_DIR = os.path.join("data", "audio")


def available() -> bool:
    return bool(os.getenv("ELEVENLABS_API_KEY"))


def narrate(text: str, voice_id: str | None = None) -> bytes | None:
    """Return MP3 bytes for `text`, or None if there's no key or the call fails."""
    voice_id = voice_id or os.getenv("ELEVENLABS_VOICE_ID", DEFAULT_VOICE)
    key = hashlib.sha1(f"{voice_id}|{MODEL_ID}|{text}".encode()).hexdigest()[:16]
    path = os.path.join(CACHE_DIR, f"{key}.mp3")
    if os.path.exists(path):
        with open(path, "rb") as f:
            return f.read()
    api_key = os.getenv("ELEVENLABS_API_KEY")
    if not api_key:
        return None
    try:
        resp = requests.post(
            API_URL.format(voice_id=voice_id),
            headers={"xi-api-key": api_key, "Content-Type": "application/json"},
            json={"text": text, "model_id": MODEL_ID},
            timeout=20,
        )
        resp.raise_for_status()
    except requests.RequestException as exc:
        print(f"[narrator] ElevenLabs call failed: {exc}")
        return None
    os.makedirs(CACHE_DIR, exist_ok=True)
    with open(path, "wb") as f:
        f.write(resp.content)
    return resp.content


if __name__ == "__main__":
    audio = narrate("Wind forecast just dropped one point four gigawatts. The market maker hasn't noticed.")
    print("OK, got audio" if audio else "No audio: set ELEVENLABS_API_KEY in .env")
