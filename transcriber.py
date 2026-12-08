import gc
import threading
from pathlib import Path
from typing import Any, Dict, Optional

_lock = threading.Lock()
_model = None
_loaded_model_size: Optional[str] = None

# Vocabulary hint helps Whisper accurately transcribe donation items, names, and light Pidgin
ORPHANAGE_INITIAL_PROMPT = (
    "Orphanage home donation voice note in English and Nigerian Pidgin. "
    "Common items: bags of rice, cartons of noodles, Indomie, beans, garri, semovita, "
    "groundnut oil, palm oil, Milo, Peak milk, sugar, salt, clothes, shoes, sandals, "
    "school bags, exercise books, textbooks, biro, pencils, Pampers, diapers, soap, "
    "detergent, Omo, toothpaste, sanitary pads, toiletries, mattress, bedsheets, "
    "mosquito nets, medicine, cash donation, Naira, visitors, church, foundation."
)


def decode_audio_to_16k_mono(audio_path: Path, sampling_rate: int = 16000):
    """
    Decode any audio file (.ogg, .opus, .m4a, .mp3, .wav, .webm, .aac) to a 16kHz mono float32
    NumPy array using PyAV directly (compatible with PyAV 11 through PyAV 19+).
    """
    try:
        import av
        import numpy as np
    except ImportError as exc:
        raise RuntimeError(
            "Voice transcription packages (faster-whisper / av) are not installed yet. "
            "Run install_voice.bat first."
        ) from exc

    chunks = []
    resampler = av.audio.resampler.AudioResampler(
        format="fltp",
        layout="mono",
        rate=sampling_rate,
    )
    with av.open(str(audio_path), mode="r") as container:
        audio_streams = [s for s in container.streams if s.type == "audio"]
        if not audio_streams:
            raise ValueError("No audio track found in the uploaded file.")
        stream = audio_streams[0]
        for frame in container.decode(stream):
            for resampled in resampler.resample(frame):
                arr = resampled.to_ndarray()
                if arr.ndim > 1:
                    arr = arr[0]
                chunks.append(arr.astype(np.float32, copy=False))
        # Flush buffered frames from the resampler
        for resampled in resampler.resample(None):
            arr = resampled.to_ndarray()
            if arr.ndim > 1:
                arr = arr[0]
            chunks.append(arr.astype(np.float32, copy=False))

    if not chunks:
        return np.zeros(0, dtype=np.float32)
    return np.concatenate(chunks, axis=0)


def _get_model(model_size: str = "base"):
    global _model, _loaded_model_size
    if model_size not in ("tiny", "base", "small"):
        model_size = "base"

    if _model is not None and _loaded_model_size == model_size:
        return _model

    # Free old model to keep RAM low on 8GB laptops
    if _model is not None:
        _model = None
        _loaded_model_size = None
        gc.collect()

    try:
        from faster_whisper import WhisperModel
    except ImportError as exc:
        raise RuntimeError(
            "Voice transcription package (faster-whisper) is not installed yet. "
            "Run: .venv\\Scripts\\pip install --default-timeout=120 faster-whisper"
        ) from exc

    _model = WhisperModel(
        model_size,
        device="cpu",
        compute_type="int8",
        cpu_threads=4,
    )
    _loaded_model_size = model_size
    return _model


def transcribe_audio(audio_path: Path, model_size: str = "base") -> Dict[str, Any]:
    """Transcribe a voice note (.ogg, .opus, .m4a, .mp3, .wav, .webm) to text."""
    audio_array = decode_audio_to_16k_mono(audio_path, sampling_rate=16000)
    if audio_array.size == 0:
        return {
            "transcript": "",
            "duration_seconds": 0.0,
            "model_used": model_size,
        }

    with _lock:
        model = _get_model(model_size)
        segments, info = model.transcribe(
            audio_array,
            language="en",
            beam_size=5,
            vad_filter=True,
            initial_prompt=ORPHANAGE_INITIAL_PROMPT,
        )
        parts = [seg.text.strip() for seg in segments if seg.text and seg.text.strip()]
        transcript = " ".join(parts).strip()

    duration = round(len(audio_array) / 16000.0, 1)
    return {
        "transcript": transcript,
        "duration_seconds": duration,
        "model_used": model_size,
    }


def unload_model():
    """Optionally release Whisper from RAM."""
    global _model, _loaded_model_size
    with _lock:
        _model = None
        _loaded_model_size = None
        gc.collect()
