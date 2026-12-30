import os

from dotenv import load_dotenv

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), os.pardir))
load_dotenv(os.path.join(ROOT, ".env"))

ENVIRONMENT = (os.getenv("ENVIRONMENT") or "DEV").strip().upper()  # DEV or PROD

OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")
MODEL_NAME = os.getenv("MODEL_NAME") or "gpt-6-luna"

ELEVENLABS_API_KEY = os.getenv("ELEVENLABS_API_KEY")
ELEVENLABS_API_URL = os.getenv("ELEVENLABS_API_URL") or "https://api.elevenlabs.io"
# The free plan only allows ElevenLabs' premade voices through the API. This one is "George".
ELEVENLABS_VOICE_ID = os.getenv("ELEVENLABS_VOICE_ID") or "JBFqnCBsd6RMkjVDRZzb"
# Tone tags need v4 or v3.
ELEVENLABS_MODEL = os.getenv("ELEVENLABS_MODEL") or "eleven_v4"

ESPEAK_VOICE = os.getenv("ESPEAK_VOICE") or "en-us"
ESPEAK_SPEED = os.getenv("ESPEAK_SPEED") or "160"  # words per minute

REQUIRED_ACCURACY = 0.8
MAX_ATTEMPTS = 4  # the first try and 3 retries

# Sites that the model may not search or open, separated by commas. The evaluation in eval/ uses this.
BLOCKED_SITES = [site.strip() for site in (os.getenv("BLOCKED_SITES") or "").split(",") if site.strip()]

MAX_COST = os.getenv("MAX_COST") or "0.50"  # US dollars of AI tokens per run

OUTPUT_PATH = os.path.join(ROOT, "output")
LOG_FILE = os.path.join(ROOT, "logs", "app.log")
