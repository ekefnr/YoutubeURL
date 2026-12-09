"""
YouTube -> MP4, servidor local.

Uso:
    python app.py
    Abrir http://127.0.0.1:5000

Requiere: Python 3.9+, ffmpeg en el PATH, y los paquetes de requirements.txt.
"""

import hmac
import os
import re
import shutil
import threading
import time
import uuid
from urllib.parse import urlparse

from flask import Flask, Response, abort, jsonify, render_template, request, send_from_directory
from yt_dlp import YoutubeDL
from yt_dlp.utils import DownloadError

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DOWNLOAD_DIR = os.path.join(BASE_DIR, "downloads")
os.makedirs(DOWNLOAD_DIR, exist_ok=True)

ALLOWED_HOSTS = {
    "youtube.com",
    "www.youtube.com",
    "m.youtube.com",
    "music.youtube.com",
    "youtu.be",
}

# Calidad máxima en MP4 (H.264 + AAC cuando es posible). Si no hay MP4 disponible,
# yt-dlp descarga el mejor formato y lo convierte/remuxea a MP4 con ffmpeg.
FORMAT = "bv*[ext=mp4]+ba[ext=m4a]/bv*+ba/b"

app = Flask(__name__)

# Acceso protegido (para alojarla en internet). Define APP_USER y APP_PASSWORD
# como variables de entorno. Si no se definen, solo se permite el uso local.
APP_USER = os.environ.get("APP_USER", "")
APP_PASSWORD = os.environ.get("APP_PASSWORD", "")


@app.before_request
def require_login():
    if not APP_PASSWORD:
        if request.remote_addr not in ("127.0.0.1", "::1"):
            return Response("Define APP_USER y APP_PASSWORD para acceder desde fuera.", 403)
        return None
    auth = request.authorization
    ok = (
        auth is not None
        and hmac.compare_digest(auth.username or "", APP_USER)
        and hmac.compare_digest(auth.password or "", APP_PASSWORD)
    )
    if not ok:
        return Response(
            "Acceso restringido.", 401,
            {"WWW-Authenticate": 'Basic realm="yt2mp4"'},
        )
    return None

jobs = {}  # job_id -> dict(status, progress, title, filename, error, created)
jobs_lock = threading.Lock()


def is_youtube_url(url: str) -> bool:
    try:
        parsed = urlparse(url)
    except ValueError:
        return False
    return parsed.scheme in ("http", "https") and parsed.hostname in ALLOWED_HOSTS


def safe_filename(title: str) -> str:
    name = re.sub(r'[\\/:*?"<>|\x00-\x1f]', "_", title).strip().strip(".")
    return (name or "video")[:150] + ".mp4"


def update_job(job_id, **fields):
    with jobs_lock:
        jobs[job_id].update(fields)


def run_download(job_id: str, url: str):
    def progress_hook(d):
        if d.get("status") == "downloading":
            total = d.get("total_bytes") or d.get("total_bytes_estimate")
            done = d.get("downloaded_bytes", 0)
            if total:
                update_job(job_id, progress=round(done / total * 100, 1))
        elif d.get("status") == "finished":
            update_job(job_id, status="processing", progress=100)

    ydl_opts = {
        "format": FORMAT,
        "merge_output_format": "mp4",
        "outtmpl": os.path.join(DOWNLOAD_DIR, f"{job_id}.%(ext)s"),
        "noplaylist": True,
        "progress_hooks": [progress_hook],
        "quiet": True,
        "no_warnings": True,
        "restrictfilenames": False,
    }

    try:
        with YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(url, download=True)
            title = info.get("title", "video")

        final_path = os.path.join(DOWNLOAD_DIR, f"{job_id}.mp4")
        if not os.path.exists(final_path):
            raise RuntimeError("No se generó el archivo MP4 (¿falta ffmpeg?).")

        update_job(
            job_id,
            status="done",
            progress=100,
            title=title,
            filename=safe_filename(title),
        )
    except DownloadError as e:
        update_job(job_id, status="error", error=f"No se pudo descargar: {e}")
    except Exception as e:  # noqa: BLE001 - queremos mostrar cualquier fallo al usuario
        update_job(job_id, status="error", error=str(e))


def cleanup_old_jobs(max_age_seconds: int = 3600):
    """Borra descargas antiguas para no llenar el disco."""
    now = time.time()
    with jobs_lock:
        expired = [j for j, v in jobs.items() if now - v["created"] > max_age_seconds]
        for job_id in expired:
            jobs.pop(job_id, None)
    for name in os.listdir(DOWNLOAD_DIR):
        path = os.path.join(DOWNLOAD_DIR, name)
        if os.path.isfile(path) and now - os.path.getmtime(path) > max_age_seconds:
            try:
                os.remove(path)
            except OSError:
                pass


@app.route("/")
def index():
    return render_template("index.html", ffmpeg_ok=shutil.which("ffmpeg") is not None)


@app.route("/api/download", methods=["POST"])
def api_download():
    cleanup_old_jobs()
    data = request.get_json(silent=True) or {}
    url = (data.get("url") or "").strip()

    if not url:
        return jsonify(error="Introduce una URL."), 400
    if not is_youtube_url(url):
        return jsonify(error="La URL no parece ser de YouTube."), 400
    if shutil.which("ffmpeg") is None:
        return jsonify(error="ffmpeg no está instalado o no está en el PATH."), 500

    job_id = uuid.uuid4().hex
    with jobs_lock:
        jobs[job_id] = {
            "status": "downloading",
            "progress": 0,
            "title": None,
            "filename": None,
            "error": None,
            "created": time.time(),
        }

    threading.Thread(target=run_download, args=(job_id, url), daemon=True).start()
    return jsonify(job_id=job_id), 202


@app.route("/api/status/<job_id>")
def api_status(job_id):
    with jobs_lock:
        job = jobs.get(job_id)
        if job is None:
            return jsonify(error="Trabajo no encontrado."), 404
        return jsonify({k: job[k] for k in ("status", "progress", "title", "error")})


@app.route("/files/<job_id>")
def get_file(job_id):
    if not re.fullmatch(r"[0-9a-f]{32}", job_id):
        abort(404)
    with jobs_lock:
        job = jobs.get(job_id)
    if job is None or job["status"] != "done":
        abort(404)
    return send_from_directory(
        DOWNLOAD_DIR,
        f"{job_id}.mp4",
        as_attachment=True,
        download_name=job["filename"],
        mimetype="video/mp4",
    )


if __name__ == "__main__":
    # Por defecto solo escucha en localhost. En un servidor usa HOST=0.0.0.0
    # junto con APP_USER y APP_PASSWORD.
    host = os.environ.get("HOST", "127.0.0.1")
    port = int(os.environ.get("PORT", "5000"))
    app.run(host=host, port=port, debug=False, threaded=True)
