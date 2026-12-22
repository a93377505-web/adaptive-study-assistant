from __future__ import annotations

import os
import re
import shutil
import tempfile
from pathlib import Path
from typing import List, Optional, Tuple
from urllib.parse import urlparse

import requests
import yt_dlp

DIRECT_MEDIA_EXTENSIONS = {".mp3", ".wav", ".m4a", ".ogg", ".flac", ".mp4", ".mkv", ".webm"}
DEFAULT_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
    )
}


def validate_url(url: str) -> str:
    url = (url or "").strip()
    if not url:
        raise ValueError("Please enter a valid URL.")
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise ValueError("URL must start with http:// or https://")
    return url


def _sanitize_name(name: str, fallback: str = "audio_from_url") -> str:
    cleaned = re.sub(r'[\\/:*?"<>|]+', "_", (name or "").strip())
    return cleaned[:100].strip(" .") or fallback


def _is_direct_media_url(url: str) -> bool:
    path = urlparse(url).path.lower()
    return any(path.endswith(ext) for ext in DIRECT_MEDIA_EXTENSIONS)


def _is_youtube_url(url: str) -> bool:
    host = (urlparse(url).netloc or "").lower()
    return any(domain in host for domain in ("youtube.com", "youtu.be", "music.youtube.com"))


def _clear_dir(path: str) -> None:
    for item in Path(path).iterdir():
        try:
            if item.is_file() or item.is_symlink():
                item.unlink()
            elif item.is_dir():
                shutil.rmtree(item, ignore_errors=True)
        except OSError:
            pass


def _download_direct(url: str, target_dir: str, progress=None) -> Tuple[str, str]:
    parsed = urlparse(url)
    filename = Path(parsed.path).name or "media.mp3"
    ext = Path(filename).suffix.lower() or ".mp3"
    stem = _sanitize_name(Path(filename).stem, "media")
    out_path = os.path.join(target_dir, f"{stem}{ext}")

    with requests.get(url, stream=True, timeout=60, headers=DEFAULT_HEADERS) as resp:
        resp.raise_for_status()
        total = int(resp.headers.get("Content-Length") or 0)
        downloaded = 0
        with open(out_path, "wb") as f:
            for chunk in resp.iter_content(chunk_size=1024 * 256):
                if chunk:
                    f.write(chunk)
                    downloaded += len(chunk)
                    if progress:
                        progress(downloaded, total)
    return out_path, stem


def _yt_dlp_strategies(url: str, cookies_browser: Optional[str]) -> List[dict]:
    base_opts = {
        "format": "bestaudio[ext=m4a]/bestaudio[ext=webm]/bestaudio/best[acodec!=none]",
        "noplaylist": True,
        "quiet": True,
        "no_warnings": False,
        "cachedir": False,
        "retries": 5,
        "fragment_retries": 5,
        "socket_timeout": 30,
        "http_chunk_size": 10 * 1024 * 1024,
    }
    if cookies_browser:
        base_opts["cookiesfrombrowser"] = (cookies_browser,)

    if not _is_youtube_url(url):
        return [base_opts]

    # Current YouTube players require JavaScript challenge solving. Enable
    # whichever supported runtimes are present, including Codex's Node.
    runtimes = {
        name: {"path": executable}
        for name in ("deno", "node", "bun", "quickjs")
        if (executable := shutil.which("qjs" if name == "quickjs" else name))
    }
    if runtimes:
        base_opts["js_runtimes"] = runtimes
    # Prefer the installed yt-dlp-ejs package; allow its official release
    # fallback when running the application in a pre-existing environment.
    base_opts["remote_components"] = ["ejs:github"]
    return [
        base_opts,
        {**base_opts, "format": "bestaudio/best[acodec!=none]", "extractor_args": {"youtube": {"player_client": ["web"]}}},
    ]

def download_audio_from_url(
    url: str,
    cookies_browser: Optional[str] = None,
    target_dir: Optional[str] = None,
    progress=None,
) -> Tuple[str, str, str]:
    """Download audio from a direct media URL or yt-dlp supported URL.

    Returns:
        (audio_file_path, display_title, temp_dir_to_cleanup)
    """
    url = validate_url(url)
    temp_dir = target_dir or tempfile.mkdtemp(prefix="audio_summarizer_")

    if _is_direct_media_url(url):
        try:
            file_path, title = _download_direct(url, temp_dir, progress)
            return file_path, title, temp_dir
        except Exception as exc:
            shutil.rmtree(temp_dir, ignore_errors=True)
            raise RuntimeError(f"Could not download the direct media file: {exc}") from exc

    strategies = _yt_dlp_strategies(url, cookies_browser)
    last_error: Optional[Exception] = None

    for opts in strategies:
        _clear_dir(temp_dir)
        def on_progress(info):
            if progress and info.get("status") in {"downloading", "finished"}:
                total = info.get("total_bytes") or info.get("total_bytes_estimate") or 0
                downloaded = info.get("downloaded_bytes") or 0
                progress(downloaded, total)
        run_opts = {
            **opts,
            "outtmpl": os.path.join(temp_dir, "%(title).80s.%(ext)s"),
            "progress_hooks": [on_progress],
        }
        try:
            with yt_dlp.YoutubeDL(run_opts) as ydl:
                info = ydl.extract_info(url, download=True)
                title = _sanitize_name(info.get("title") or "audio_from_url")
                downloaded_path = ydl.prepare_filename(info)

            if not os.path.exists(downloaded_path):
                files = [p for p in Path(temp_dir).iterdir() if p.is_file() and not p.name.endswith(".part")]
                if not files:
                    raise RuntimeError("No audio file was found after downloading.")
                downloaded_path = str(files[0])

            return downloaded_path, title, temp_dir
        except Exception as exc:
            last_error = exc

    shutil.rmtree(temp_dir, ignore_errors=True)
    raise RuntimeError(
        f"تعذر تنزيل الصوت من الرابط: {last_error}\n"
        "تحقق من إتاحة الفيديو واتصال الإنترنت. قد تحتاج إلى رفع ملف الصوت أو الفيديو مباشرة."
    ) from last_error


