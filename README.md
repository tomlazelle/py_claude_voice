# Columbia Self Storage Voice Assistant

An AI-powered voice assistant for Columbia Self Storage (Dingmans Ferry, PA).
Customers can call a Twilio phone number and speak with **Alex**, a virtual agent
who answers questions, recommends units, takes reservations, sends payment links,
and provides gate codes.

---

## Architecture

```text
Phone call → Twilio → POST /voice/incoming  (Flask)
               ↓
         Twilio STT (SpeechResult)
               ↓
         POST /voice/respond
               ↓
         VoiceChat.chat()  →  Claude (Anthropic)
               ↓
         OpenAI TTS  →  MP3 served via /audio/<file>
               ↓
         TwiML <Play>  →  Twilio plays audio to caller
               ↓
         <Gather>  →  listens for next utterance  →  loop
```

A local push-to-talk app (`app.py`) also exists for desktop testing —
it uses the microphone, Whisper STT, and speakers directly.

---

## Features

| Capability | How it works |
| --- | --- |
| Answer questions | Claude + static facility knowledge base |
| Recommend a unit | Claude asks questions, suggests best size/type |
| Find a unit | Claude confirms availability and price from context |
| Make a reservation | Claude collects info → saves `.txt` file + sends confirmation email |
| Make a payment | Twilio SMS sent to caller with payment portal link |
| Get gate code | Random 4-digit code generated and read aloud |
| Graceful hang-up | `end_call` tool triggers TwiML `<Hangup>` |

---

## File Structure

```text
py_claude_voice/
├── server.py          # Flask webhook server (Twilio Voice)
├── app.py             # Local push-to-talk app
├── chatbot.py         # VoiceChat class — Claude multi-turn conversation
├── config.py          # Constants, system prompt, tool definitions
├── reservations.py    # save_reservation() + confirmation email
├── tts.py             # speak() — OpenAI TTS, returns MP3 bytes
├── stt.py             # transcribe() — OpenAI Whisper STT
├── audio.py           # record_audio() + play_audio() (local app only)
├── templates/
│   └── privacy.html   # Privacy policy web page (/privacy route)
├── tts_audio/         # Generated MP3s served to Twilio (auto-created, gitignored)
├── reservations/      # Saved reservation .txt files (auto-created, gitignored)
├── .env               # API keys and config (never committed)
├── .gitignore
├── PRIVACY.md
├── README.md
└── requirements.txt
```

---

## Setup

### 1. Install dependencies

```bash
pip install -r requirements.txt
```

### 2. Configure environment

Create a `.env` file in the project root and fill in:

```env
ANTHROPIC_API_KEY=sk-ant-...
OPENAI_API_KEY=sk-proj-...
TWILIO_ACCOUNT_SID=ACxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx
TWILIO_AUTH_TOKEN=xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx
TWILIO_PHONE_NUMBER=+1XXXXXXXXXX

MAILPIT_HOST=localhost
MAILPIT_PORT=1025
MAIL_FROM=alex@columbiaselfstorage.com

PAYMENT_URL=https://your-payment-portal.com/pay
```

### 3. Run the server

```bash
python server.py
```

Flask starts on port 5000. Static audio files (greeting, goodbye, no-speech)
are pre-generated at startup.

### 4. Expose publicly with ngrok

```bash
ngrok http 5000
```

### 5. Configure Twilio

In the [Twilio Console](https://console.twilio.com), set your phone number webhooks:

| Field | Value |
| --- | --- |
| Voice URL | `https://<ngrok-id>.ngrok.io/voice/incoming` (HTTP POST) |
| Status Callback URL | `https://<ngrok-id>.ngrok.io/voice/status` (HTTP POST) |

---

## Local Push-to-Talk (desktop testing)

```bash
python app.py
```

- Press **Enter** to start recording
- Press **Enter** again to stop and send to Alex
- Type `reset` to clear conversation history
- Type `quit` to exit

---

## Email Confirmations (MailPit)

Reservation confirmation emails are sent via a local SMTP relay.
[MailPit](https://github.com/axllent/mailpit) is recommended for development:

```bash
# Install (Windows)
winget install axllent.mailpit

# Run
mailpit
```

Web UI available at `http://localhost:8025`.

---

## Privacy

See [PRIVACY.md](PRIVACY.md) or visit `/privacy` on the running server.
