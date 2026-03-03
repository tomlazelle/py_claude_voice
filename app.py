import os
import queue
import re
import threading

from audio import play_audio, record_audio
from chatbot import VoiceChat
from stt import transcribe
from tts import speak

# Split on sentence-ending punctuation followed by whitespace
_SENTENCE_RE = re.compile(r'(?<=[.!?])\s+')

BANNER = """
=======================================================
  SecureSpace Self Storage — Voice Assistant (Alex)
=======================================================
Commands:
  Press Enter        → start recording
  Press Enter again  → stop recording and send
  Type 'reset'       → start a new conversation
  Type 'quit'        → exit
=======================================================
"""


def main():
    print(BANNER)
    chat = VoiceChat()

    while True:
        try:
            cmd = input(
                "Press Enter to speak (or type 'quit' / 'reset'): "
            ).strip().lower()
        except (KeyboardInterrupt, EOFError):
            print("\nGoodbye!")
            break

        if cmd == "quit":
            print("Goodbye!")
            break

        if cmd == "reset":
            chat.reset()
            print("Conversation reset. Starting fresh.\n")
            continue

        # cmd is empty string (user just pressed Enter) — begin recording
        print("Listening... Press Enter to stop.")
        audio_path = record_audio()

        if audio_path is None:
            print("No audio captured. Try again.\n")
            continue

        try:
            print("Transcribing...")
            user_text = transcribe(audio_path)
        finally:
            os.unlink(audio_path)

        if not user_text:
            print("No speech detected. Try again.\n")
            continue

        print(f"\nYou: {user_text}")
        print("Alex: ", end="", flush=True)

        # --- Streaming pipeline ---
        # Stage 1 (chunker thread): stream tokens from Claude, accumulate into
        #   sentences, put each sentence onto sentence_q.
        # Stage 2 (tts thread): pull sentences, generate TTS audio, put onto
        #   audio_q — runs in parallel with stage 1.
        # Stage 3 (main thread): pull audio chunks and play them immediately,
        #   so playback of sentence N overlaps with TTS generation of sentence N+1.

        sentence_q = queue.Queue()
        audio_q = queue.Queue()

        def chunker():
            buf = ""
            for token in chat.chat_stream(user_text):
                buf += token
                parts = _SENTENCE_RE.split(buf)
                for sentence in parts[:-1]:
                    if sentence.strip():
                        sentence_q.put(sentence.strip())
                buf = parts[-1]
            if buf.strip():
                sentence_q.put(buf.strip())
            sentence_q.put(None)  # sentinel

        def tts_worker():
            while True:
                sentence = sentence_q.get()
                if sentence is None:
                    audio_q.put(None)  # propagate sentinel
                    break
                audio_q.put((sentence, speak(sentence)))

        threading.Thread(target=chunker, daemon=True).start()
        threading.Thread(target=tts_worker, daemon=True).start()

        while True:
            item = audio_q.get()
            if item is None:
                break
            sentence, audio_bytes = item
            print(sentence, end=" ", flush=True)
            play_audio(audio_bytes)

        print("\n")


if __name__ == "__main__":
    main()
