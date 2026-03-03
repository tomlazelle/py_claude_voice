import re

from openai import OpenAI
from config import OPENAI_API_KEY, WHISPER_MODEL

_client = OpenAI(api_key=OPENAI_API_KEY)

# Primes Whisper to output email addresses in standard format
_WHISPER_PROMPT = (
    "Customer support call for a self-storage facility. "
    "Email addresses may be mentioned, for example: "
    "tom@work.com or john.doe@example.org"
)

# Matches spoken email patterns like "tom at work dot com"
# Also handles dots in local part: "john dot smith at company dot org"
_SPOKEN_EMAIL_RE = re.compile(
    r'\b'
    r'([\w+\-]+(?:\s+dot\s+[\w+\-]+)*)'   # local part
    r'\s+at\s+'                             # "at"
    r'([\w\-]+(?:\s+dot\s+[\w\-]+)*)'      # domain
    r'\b',
    re.IGNORECASE,
)


def _fix_spoken_email(m: re.Match) -> str:
    local = re.sub(r'\s+dot\s+', '.', m.group(1), flags=re.IGNORECASE)
    domain = re.sub(r'\s+dot\s+', '.', m.group(2), flags=re.IGNORECASE)
    return f"{local}@{domain}"


def _normalize(text: str) -> str:
    """Convert verbal email patterns to standard email format."""
    return _SPOKEN_EMAIL_RE.sub(_fix_spoken_email, text)


def transcribe(audio_file_path: str) -> str:
    """
    Sends a WAV file to OpenAI Whisper and returns the transcribed text,
    with verbal email addresses normalized to standard format.
    """
    with open(audio_file_path, "rb") as f:
        transcript = _client.audio.transcriptions.create(
            model=WHISPER_MODEL,
            file=f,
            response_format="text",
            prompt=_WHISPER_PROMPT,
        )
    return _normalize(transcript.strip())
