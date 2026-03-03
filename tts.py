from openai import OpenAI
from config import OPENAI_API_KEY, TTS_MODEL, TTS_VOICE

_client = OpenAI(api_key=OPENAI_API_KEY)


def speak(text: str) -> bytes:
    """
    Converts text to speech using OpenAI TTS.
    Returns raw audio bytes (MP3) ready for playback.
    """
    response = _client.audio.speech.create(
        model=TTS_MODEL,
        voice=TTS_VOICE,
        input=text,
        response_format="mp3",
    )
    return response.content
