from __future__ import annotations

from dataclasses import dataclass
from typing import List, Optional, Tuple

from faster_whisper import WhisperModel


@dataclass
class TranscriptSegment:
    start: float
    end: float
    text: str


@dataclass
class TranscriptionResult:
    language: str
    language_probability: float
    duration: float
    device_used: str
    compute_type: str
    segments: List[TranscriptSegment]

    @property
    def full_text(self) -> str:
        return " ".join(seg.text.strip() for seg in self.segments if seg.text.strip())

    @property
    def timestamped_text(self) -> str:
        lines = []
        for seg in self.segments:
            text = seg.text.strip()
            if not text:
                continue
            lines.append(f"[{format_timestamp(seg.start)} - {format_timestamp(seg.end)}] {text}")
        return "\n".join(lines)


def format_timestamp(seconds: float) -> str:
    total = max(0, int(seconds))
    hours, rem = divmod(total, 3600)
    minutes, secs = divmod(rem, 60)
    if hours > 0:
        return f"{hours:02d}:{minutes:02d}:{secs:02d}"
    return f"{minutes:02d}:{secs:02d}"


def _candidate_configs(device_preference: str) -> List[Tuple[str, str]]:
    if device_preference == "cpu":
        return [("cpu", "int8")]
    if device_preference == "cuda":
        return [("cuda", "int8_float16"), ("cuda", "float16"), ("cuda", "int8")]
    return [("cuda", "int8_float16"), ("cuda", "float16"), ("cpu", "int8")]


def load_whisper_model(
    model_size: str = "small",
    device_preference: str = "auto",
) -> Tuple[WhisperModel, str, str]:
    last_error: Optional[Exception] = None
    for device, compute_type in _candidate_configs(device_preference):
        try:
            try:
                model = WhisperModel(model_size, device=device, compute_type=compute_type, local_files_only=True)
            except Exception:
                model = WhisperModel(model_size, device=device, compute_type=compute_type)
            return model, device, compute_type
        except Exception as exc:
            last_error = exc
    raise RuntimeError(f"Failed to load Whisper model ({model_size}): {last_error}")


def transcribe_file(
    file_path: str,
    model_size: str = "small",
    language: Optional[str] = None,
    device_preference: str = "auto",
    model_bundle: Optional[Tuple[WhisperModel, str, str]] = None,
    progress=None,
) -> TranscriptionResult:
    if model_bundle is not None:
        model, device_used, compute_type = model_bundle
    else:
        model, device_used, compute_type = load_whisper_model(model_size, device_preference)

    try:
        segments_iter, info = model.transcribe(
            file_path,
            language=language,
            beam_size=5,
            vad_filter=True,
            vad_parameters={"min_silence_duration_ms": 500},
        )
        segments = []
        for seg in segments_iter:
            segments.append(TranscriptSegment(start=seg.start, end=seg.end, text=seg.text))
            if progress:
                progress(seg.end, info.duration)
    except Exception:
        # On Windows, CUDA/cuDNN DLLs may be missing at inference time even if model init succeeded.
        if device_preference == "auto" and device_used == "cuda":
            cpu_model, device_used, compute_type = load_whisper_model(model_size, "cpu")
            segments_iter, info = cpu_model.transcribe(
                file_path,
                language=language,
                beam_size=5,
                vad_filter=True,
                vad_parameters={"min_silence_duration_ms": 500},
            )
            segments = [
                TranscriptSegment(start=seg.start, end=seg.end, text=seg.text)
                for seg in segments_iter
            ]
        else:
            raise

    return TranscriptionResult(
        language=info.language or "unknown",
        language_probability=float(info.language_probability or 0.0),
        duration=float(info.duration or 0.0),
        device_used=device_used,
        compute_type=compute_type,
        segments=segments,
    )


