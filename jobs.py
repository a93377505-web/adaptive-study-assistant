"""A cancellable extraction job. Each worker owns one temporary directory."""
import json
import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

ROOT = Path(__file__).resolve().parent


def link_key(url):
    parts = urlsplit(url.strip())
    host = (parts.hostname or "").lower()
    if host in {"youtube.com", "www.youtube.com", "m.youtube.com", "youtu.be"}:
        video = parse_qs(parts.query).get("v", [""])[0]
        if not video and (host == "youtu.be" or parts.path.startswith(("/shorts/", "/live/"))):
            video = parts.path.rstrip("/").split("/")[-1]
        if video:
            return "youtube:" + video
    return "url:" + url.strip()


class Job:
    def __init__(self, key, title, folder):
        self.id = uuid.uuid4().hex
        self.key = key
        self.title = title
        self.folder = folder
        self.cancel = threading.Event()
        self.status = {"state": "running", "phase": "preparing", "percent": None}
        self.result = None

    def snapshot(self):
        return {"id": self.id, "title": self.title, **self.status,
                **({"result": self.result} if self.result is not None else {})}


class JobManager:
    def __init__(self):
        self.lock = threading.Lock()
        self.jobs = {}

    def get(self, job_id):
        with self.lock:
            job = self.jobs.get(job_id)
            if job is None:
                raise ValueError("جلسة المعالجة غير موجودة.")
            return job.snapshot()

    def start(self, spec, raw=None):
        if spec.get("kind") == "generation":
            key = "generation:" + hashlib.sha256(json.dumps(spec, sort_keys=True).encode()).hexdigest()
            title = spec["source"]["label"]
        else:
            key = link_key(spec["url"]) if "url" in spec else "file:" + spec["name"]
            title = spec.get("name", spec.get("url"))
        with self.lock:
            for job in self.jobs.values():
                if job.status["state"] in {"running", "cancelling"}:
                    if raw is None and job.key == key:
                        return job.snapshot()
                    raise ValueError("هناك عملية استخراج قيد التنفيذ. ألغها قبل البدء بعملية جديدة.")
            # Keep only a small history so a reload can recover the most recent result.
            for job_id in list(self.jobs)[:-3]:
                del self.jobs[job_id]
            folder = Path(tempfile.mkdtemp(prefix="adaptive_study_job_"))
            job = Job(key, title, folder)
            try:
                if raw is not None:
                    (folder / "upload").write_bytes(raw)
                (folder / "spec.json").write_text(json.dumps(spec), encoding="utf-8")
                self.jobs[job.id] = job
                threading.Thread(target=self.run, args=(job,), daemon=True).start()
            except BaseException:
                shutil.rmtree(folder, ignore_errors=True)
                raise
            return job.snapshot()

    def update(self, job, **status):
        with self.lock:
            job.status = {**job.status, **status}

    def cancel_job(self, job_id):
        with self.lock:
            job = self.jobs.get(job_id)
            if job is None:
                raise ValueError("جلسة المعالجة غير موجودة.")
            if job.status["state"] == "running":
                job.cancel.set()
                job.status = {**job.status, "state": "cancelling"}
            return job.snapshot()

    def cancel_all(self):
        with self.lock:
            jobs = list(self.jobs.values())
            for job in jobs:
                if job.status["state"] == "running":
                    job.cancel.set()
                    job.status = {**job.status, "state": "cancelling"}
        for job in jobs:
            if job.status["state"] == "cancelling":
                deadline = time.monotonic() + 10
                while job.status["state"] == "cancelling" and time.monotonic() < deadline:
                    time.sleep(.1)

    def run(self, job):
        folder = job.folder
        process = None
        state = "failed"
        error = None
        result = None
        try:
            if job.cancel.is_set():
                state = "cancelled"
                return
            process = subprocess.Popen(
                [sys.executable, str(ROOT / "extract_worker.py"), str(folder)],
                cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
            )
            while process.poll() is None:
                if job.cancel.wait(.25):
                    # Terminate only the worker created for this job. Its
                    # media files are all inside the directory owned by us.
                    process.terminate()
                    process.wait(timeout=10)
                    state = "cancelled"
                    return
                try:
                    progress = json.loads((folder / "progress.json").read_text(encoding="utf-8"))
                    if not job.cancel.is_set():
                        self.update(job, **progress)
                except (OSError, ValueError):
                    pass
            if job.cancel.is_set():
                state = "cancelled"
                return
            if process.returncode != 0:
                try:
                    error = json.loads((folder / "error.json").read_text(encoding="utf-8"))["error"]
                except (OSError, ValueError, KeyError):
                    error = "تعذرت معالجة المصدر."
                return
            result = json.loads((folder / "result.json").read_text(encoding="utf-8"))
            if not result.get("sources") and not result.get("item"):
                error = "لا يوجد نص قابل للاستخراج. قد يحتاج PDF المصور إلى OCR."
                return
            state = "complete"
        except Exception as exc:
            error = str(exc)
        finally:
            if process is not None and process.poll() is None:
                process.kill()
                process.wait()
            # Windows can briefly hold file handles after terminating the worker.
            cleanup_error = None
            for _ in range(20):
                try:
                    shutil.rmtree(folder)
                    cleanup_error = None
                    break
                except FileNotFoundError:
                    cleanup_error = None
                    break
                except OSError as exc:
                    cleanup_error = str(exc)
                    time.sleep(.15)
            if cleanup_error:
                state, error = "failed", "تعذر تنظيف الملفات المؤقتة: " + cleanup_error
            with self.lock:
                if job.cancel.is_set() and state == "complete":
                    state = "cancelled"
                job.result = result if state == "complete" else None
                job.status = {"state": state, "phase": state, "percent": 100 if state == "complete" else None}
                if error:
                    job.status["error"] = error


JOBS = JobManager()


