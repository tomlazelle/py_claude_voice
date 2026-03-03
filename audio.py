import io
import os
import tempfile
import threading
import wave

import numpy as np
import sounddevice as sd
import soundfile as sf

SAMPLE_RATE = 16000
CHANNELS = 1


def record_audio() -> str:
    """
    Records from the microphone until the user presses Enter.
    Returns the path to a temporary WAV file containing the recording.
    Caller is responsible for deleting the file after use.
    """
    frames = []
    stop_event = threading.Event()

    def callback(indata, frame_count, time_info, status):
        if not stop_event.is_set():
            frames.append(indata.copy())

    with sd.InputStream(
        samplerate=SAMPLE_RATE,
        channels=CHANNELS,
        dtype="int16",
        callback=callback,
    ):
        input()  # blocks until user presses Enter
        stop_event.set()

    if not frames:
        return None

    audio_data = np.concatenate(frames, axis=0)

    tmp = tempfile.NamedTemporaryFile(suffix=".wav", delete=False)
    tmp_path = tmp.name
    tmp.close()

    with wave.open(tmp_path, "wb") as wf:
        wf.setnchannels(CHANNELS)
        wf.setsampwidth(2)  # 16-bit = 2 bytes
        wf.setframerate(SAMPLE_RATE)
        wf.writeframes(audio_data.tobytes())

    return tmp_path


def play_audio(audio_bytes: bytes) -> None:
    """
    Plays raw audio bytes (MP3 from OpenAI TTS) through the default speakers.
    Blocks until playback is complete.
    """
    data, samplerate = sf.read(io.BytesIO(audio_bytes))
    sd.play(data, samplerate)
    sd.wait()
