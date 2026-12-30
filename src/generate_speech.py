"""Create one MP3 per part of a transcript YAML.

DEV   espeak, a free local command that needs no key
PROD  ElevenLabs, with breaks and tone. On its free plan: non-commercial use only,
      and the published title must include "elevenlabs.io".
"""
import os
import subprocess

import requests

from config import (
    ELEVENLABS_API_KEY, ELEVENLABS_API_URL, ELEVENLABS_MODEL, ELEVENLABS_VOICE_ID,
    ENVIRONMENT, ESPEAK_SPEED, ESPEAK_VOICE,
)
from transcript import load_parts
from utils.fs import load_file
from utils.logger import log_info


def run(command, data):
    result = subprocess.run(command, input=data, capture_output=True)
    if result.returncode or not result.stdout:
        raise RuntimeError(f"{command[0]} failed: {result.stderr.decode()}")
    return result.stdout


def synthesize_espeak(text):
    wav = run(["espeak", "-v", ESPEAK_VOICE, "-s", ESPEAK_SPEED, "--stdin", "--stdout"], text.encode())
    return run(["ffmpeg", "-loglevel", "error", "-i", "pipe:0", "-b:a", "128k", "-f", "mp3", "pipe:1"], wav)


def synthesize_elevenlabs(text):
    response = requests.post(
        f"{ELEVENLABS_API_URL}/v1/text-to-speech/{ELEVENLABS_VOICE_ID}",
        params={"output_format": "mp3_44100_128"},
        headers={"xi-api-key": ELEVENLABS_API_KEY},
        json={"text": text, "model_id": ELEVENLABS_MODEL},
        timeout=120,
    )
    if not response.ok:
        raise RuntimeError(f"ElevenLabs returned {response.status_code}: {response.text[:300]}")
    if not response.headers.get("Content-Type", "").startswith("audio/") or not response.content:
        raise RuntimeError("ElevenLabs returned no audio")
    return response.content


def add_markup(part, is_last):
    """The part's text with ElevenLabs tags for breaks and tone."""
    text = part.text
    if part.reasoning:
        text = text.replace(part.reasoning, f"[pause] [thoughtful] {part.reasoning}", 1)
    if part.tone:
        text = f"[{part.tone}] {text}"
    if part.question:
        text = f"{text} [long pause]"
    if is_last:
        text = f"[long pause] {text}"
    return text


def check_voice():
    if ENVIRONMENT not in ("DEV", "PROD"):
        raise ValueError(f"ENVIRONMENT must be DEV or PROD, not '{ENVIRONMENT}'")
    if ENVIRONMENT == "PROD" and not ELEVENLABS_API_KEY:
        raise ValueError("ENVIRONMENT is PROD: add ELEVENLABS_API_KEY to .env")


def is_current(path, source):
    """True if the MP3 was already made from the same text and voice."""
    return os.path.exists(path) and os.path.exists(path + ".txt") and load_file(path + ".txt") == source


def generate_speech(yaml_path, output_path):
    check_voice()
    is_prod = ENVIRONMENT == "PROD"
    voice = f"elevenlabs {ELEVENLABS_VOICE_ID} {ELEVENLABS_MODEL}" if is_prod else f"espeak {ESPEAK_VOICE} {ESPEAK_SPEED}"
    parts = load_parts(yaml_path)
    os.makedirs(output_path, exist_ok=True)
    for part in parts:
        text = add_markup(part, part is parts[-1]) if is_prod else part.text
        path = os.path.join(output_path, part.audio)
        source = f"{voice}\n{text}"
        if is_current(path, source):
            log_info(f"   {part.audio}: unchanged, skipped")
            continue
        try:
            audio = synthesize_elevenlabs(text) if is_prod else synthesize_espeak(text)
        except Exception as e:
            raise RuntimeError(f"Could not create speech for '{part.part}': {e}") from e
        with open(path, "wb") as file:
            file.write(audio)
        with open(path + ".txt", "w", encoding="utf-8") as file:
            file.write(source)
        log_info(f"   {part.audio}: {len(text)} characters")
