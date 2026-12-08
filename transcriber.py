import gc
import threading
from pathlib import Path
from typing import Dict, Any, Optional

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
    with _lock:
        model = _get_model(model_size)
        segments, info = model.transcribe(
            str(audio_path),
            language="en",
            beam_size=5,
            vad_filter=True,
            initial_prompt=ORPHANAGE_INITIAL_PROMPT,
        )
        parts = [seg.text.strip() for seg in segments if seg.text and seg.text.strip()]
        transcript = " ".join(parts).strip()

    return {
        "transcript": transcript,
        "duration_seconds": round(getattr(info, "duration", 0.0) or 0.0, 1),
        "model_used": model_size,
    }


def unload_model():
    """Optionally release Whisper from RAM."""
    global _model, _loaded_model_size
    with _lock:
        _model = None
        _loaded_model_size = None
        gc.collect()
