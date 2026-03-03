"""
Twilio Voice webhook server for the Columbia Self Storage voice assistant.

Flow:
  Customer calls Twilio number
    → POST /voice/incoming  (greet + start listening)
    → POST /voice/respond   (customer spoke → Claude → reply → listen again)
    → POST /voice/status    (call ended → clean up session)

Setup:
  1. pip install twilio flask
  2. Fill in TWILIO_ACCOUNT_SID and TWILIO_AUTH_TOKEN in .env
  3. Run:  python server.py
  4. Expose publicly: ngrok http 5000
  5. In Twilio console, set phone number webhooks:
       Voice URL        → https://<ngrok-id>.ngrok.io/voice/incoming  (HTTP POST)
       Status Callback  → https://<ngrok-id>.ngrok.io/voice/status    (HTTP POST)

Latency optimisations:
  - Static phrases (greeting, goodbye, no-speech) are converted to audio once
    at startup and reused for every call — zero TTS API calls for those.
  - Claude's response is split into sentences; all TTS files are generated in
    parallel so a 3-sentence reply takes ~1.5 s instead of ~4.5 s.
"""

import concurrent.futures
import os
import re
import uuid

from flask import (
    Flask,
    abort,
    after_this_request,
    render_template,
    request,
    send_from_directory,
)
from twilio.request_validator import RequestValidator
from twilio.twiml.voice_response import Gather, VoiceResponse
from werkzeug.middleware.proxy_fix import ProxyFix

from chatbot import VoiceChat
from config import TWILIO_AUTH_TOKEN
from tts import speak

app = Flask(__name__)
# Trust X-Forwarded-Host / X-Forwarded-Proto from ngrok so request.url
# matches the public URL that Twilio signed.
app.wsgi_app = ProxyFix(app.wsgi_app, x_proto=1, x_host=1)

_validator = RequestValidator(TWILIO_AUTH_TOKEN)

# Active call sessions keyed by Twilio CallSid
_sessions: dict[str, VoiceChat] = {}

# Directory for TTS audio files served to Twilio
_AUDIO_DIR = os.path.join(os.path.dirname(__file__), "tts_audio")
os.makedirs(_AUDIO_DIR, exist_ok=True)

# Split on sentence-ending punctuation (same pattern as app.py)
_SENTENCE_RE = re.compile(r'(?<=[.!?])\s+')

_GREETING = (
    "Thank you for calling Columbia Self Storage in Dingmans Ferry. "
    "My name is Alex and I am here to help. "
    "I can help you recommend a storage unit, find a specific size, "
    "make a reservation, process a payment, or get your gate code. "
    "How can I assist you today?"
)
_NO_SPEECH = (
    "I am sorry, I did not catch that. "
    "Could you please repeat your question?"
)
_GOODBYE = (
    "Thank you for calling Columbia Self Storage. "
    "Have a great day and we look forward to helping you."
)

_GATHER_OPTS = {
    "input": "speech",
    "action": "/voice/respond",
    "speechTimeout": "auto",
    "language": "en-US",
}


# ---------------------------------------------------------------------------
# Audio helpers
# ---------------------------------------------------------------------------

def _save_audio(text: str, filename: str) -> str:
    """Generate TTS for text, write to _AUDIO_DIR/filename, return filename."""
    filepath = os.path.join(_AUDIO_DIR, filename)
    with open(filepath, "wb") as f:
        f.write(speak(text))
    return filename


# Pre-bake fixed phrases once at startup (static_ prefix = never deleted)
print("Pre-generating static audio files...")
_GREETING_FILE = _save_audio(_GREETING, "static_greeting.mp3")
_NO_SPEECH_FILE = _save_audio(_NO_SPEECH, "static_no_speech.mp3")
_GOODBYE_FILE = _save_audio(_GOODBYE, "static_goodbye.mp3")
print("Static audio ready.")


def _audio_url(filename: str) -> str:
    """Return the public URL Twilio can use to fetch an audio file."""
    return f"{request.url_root.rstrip('/')}/audio/{filename}"


def _validate_twilio() -> None:
    """Abort with 403 if the request did not originate from Twilio."""
    signature = request.headers.get("X-Twilio-Signature", "")
    if not _validator.validate(request.url, request.form, signature):
        abort(403)


def _tts_files(text: str) -> list[str]:
    """
    Split text into sentences and generate a TTS MP3 for each in parallel.
    Returns a list of filenames in _AUDIO_DIR (to be deleted after serving).
    """
    sentences = [s.strip() for s in _SENTENCE_RE.split(text.strip()) if s.strip()]
    if not sentences:
        sentences = [text.strip()]

    filenames = [f"{uuid.uuid4().hex}.mp3" for _ in sentences]

    with concurrent.futures.ThreadPoolExecutor() as executor:
        list(executor.map(lambda p: _save_audio(*p), zip(sentences, filenames)))

    return filenames


def _make_gather(response_text: str) -> str:
    """
    Speak response_text (sentences in parallel TTS) then open a Gather
    to listen for the caller's next turn. Falls back to pre-baked goodbye
    if no speech is detected — no extra TTS call needed.
    """
    resp = VoiceResponse()
    for fn in _tts_files(response_text):
        resp.play(_audio_url(fn))
    resp.append(Gather(**_GATHER_OPTS))
    resp.play(_audio_url(_GOODBYE_FILE))   # pre-baked, no API call
    return str(resp)


def _make_hangup(farewell_text: str) -> str:
    """Speak farewell (parallel TTS) then hang up."""
    resp = VoiceResponse()
    for fn in _tts_files(farewell_text):
        resp.play(_audio_url(fn))
    resp.hangup()
    return str(resp)


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------

@app.route("/privacy")
def privacy():
    """Serve the privacy policy page."""
    return render_template("privacy.html")


@app.route("/audio/<filename>")
def serve_audio(filename: str):
    """Serve a TTS audio file. Delete dynamic files (non-static) after delivery."""
    filepath = os.path.join(_AUDIO_DIR, filename)

    if not filename.startswith("static_"):
        @after_this_request
        def cleanup(response):
            try:
                os.remove(filepath)
            except OSError:
                pass
            return response

    return send_from_directory(_AUDIO_DIR, filename)


@app.route("/voice/incoming", methods=["POST"])
def incoming():
    """Handle a new inbound call — play pre-baked greeting instantly."""
    _validate_twilio()
    call_sid = request.form["CallSid"]
    caller_phone = request.form.get("From", "")
    _sessions[call_sid] = VoiceChat(caller_phone=caller_phone)
    resp = VoiceResponse()
    resp.play(_audio_url(_GREETING_FILE))
    resp.append(Gather(**_GATHER_OPTS))
    return str(resp)


@app.route("/voice/respond", methods=["POST"])
def respond():
    """Handle the customer's spoken input and return Alex's reply."""
    _validate_twilio()
    call_sid = request.form.get("CallSid", "")
    speech = request.form.get("SpeechResult", "").strip()

    chat = _sessions.get(call_sid)
    if not chat:
        caller_phone = request.form.get("From", "")
        _sessions[call_sid] = VoiceChat(caller_phone=caller_phone)
        resp = VoiceResponse()
        resp.play(_audio_url(_GREETING_FILE))
        resp.append(Gather(**_GATHER_OPTS))
        return str(resp)

    if not speech:
        resp = VoiceResponse()
        resp.play(_audio_url(_NO_SPEECH_FILE))
        resp.append(Gather(**_GATHER_OPTS))
        return str(resp)

    response_text = chat.chat(speech)

    if chat.should_end_call:
        _sessions.pop(call_sid, None)
        return _make_hangup(response_text)

    return _make_gather(response_text)


@app.route("/voice/status", methods=["POST"])
def status():
    """Handle Twilio call status callbacks — clean up finished sessions."""
    _validate_twilio()
    call_sid = request.form.get("CallSid", "")
    call_status = request.form.get("CallStatus", "")
    if call_status in ("completed", "failed", "busy", "no-answer"):
        _sessions.pop(call_sid, None)
    return "", 204


if __name__ == "__main__":
    app.run(port=5000, debug=True)
