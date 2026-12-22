"""Isolated media/PDF extraction worker, allowing immediate cancellation."""
import json
import os
import sys
import time
from pathlib import Path

from sources import media_sources, pdf_sources

MEDIA = {".mp3", ".wav", ".m4a", ".ogg", ".flac", ".mp4", ".mkv", ".webm", ".aac", ".mov", ".opus"}


def write_json(path, data):
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    os.replace(temp, path)


def run(folder):
    spec = json.loads((folder / "spec.json").read_text(encoding="utf-8"))
    last_update = 0

    def report(phase, position=0, total=0):
        nonlocal last_update
        now = time.monotonic()
        if position and (not total or position < total) and now - last_update < .35:
            return
        last_update = now
        percent = round(100 * min(position, total) / total, 1) if total > 0 else None
        try:
            write_json(folder / "progress.json", {
                "phase": phase, "position": position, "total": total, "percent": percent
            })
        except OSError:
            # A short-lived reader lock must not interrupt extraction.
            pass

    if spec.get("kind") == "generation":
        from app import generate, PROVIDER
        report("generating")
        if hasattr(PROVIDER, "progress"):
            PROVIDER.progress = lambda chars: report("generating", chars)
        return {"item": generate(spec["source"], spec["model"])}
    if "url" in spec:
        from downloader import download_audio_from_url
        report("downloading")
        media_dir = folder / "media"
        media_dir.mkdir()
        path, title, _ = download_audio_from_url(spec["url"], target_dir=str(media_dir),
                                                 progress=lambda done, total: report("downloading", done, total))
    else:
        title = spec["name"]
        suffix = Path(title).suffix.lower()
        if suffix == ".pdf":
            report("pdf")
            return {"title": title, "sources": pdf_sources(
                (folder / "upload").read_bytes(),
                lambda done, total: report("pdf", done, total))}
        if suffix not in MEDIA:
            raise ValueError("صيغة الملف غير مدعومة.")
        path = folder / ("media" + suffix)
        (folder / "upload").replace(path)

    from transcriber import load_whisper_model, transcribe_file

    report("loading_model")
    model = os.getenv("STUDY_WHISPER_MODEL", "small")
    # CPU is always available; the job is isolated from the web server.
    bundle = load_whisper_model(model, "cpu")
    report("transcribing")
    transcription = transcribe_file(str(path), model_size=model, device_preference="cpu", model_bundle=bundle,
                                    progress=lambda done, total: report("transcribing", done, total))
    sources = media_sources(transcription.segments)
    for source in sources:
        source["language"] = transcription.language
    return {"title": title, "sources": sources}


if __name__ == "__main__":
    folder = Path(sys.argv[1])
    try:
        write_json(folder / "result.json", run(folder))
    except Exception as exc:
        write_json(folder / "error.json", {"error": str(exc)})
        sys.exit(1)





