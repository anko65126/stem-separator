#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Personal stem separator (private use only).

Upload a song file (mp3 / wav / m4a / flac) or pick a file that the
sibling personal downloader already saved, and this server runs
Demucs (Meta's open-source source-separation model) locally to split
it into stems:

  vocals.wav/mp3   - ボーカル
  drums.wav/mp3    - ドラム
  bass.wav/mp3     - ベース
  other.wav/mp3    - その他（ギター・ピアノなど）
  karaoke.wav/mp3  - カラオケ（ボーカル以外をミックス）
  (vocals stem itself is the "vocals only" output)

Design:
  - Python standard library only (http.server). No framework.
  - Shells out to `python -m demucs` and ffmpeg, installed separately.
    Model weights are NOT vendored; demucs downloads them on first run.
  - Binds to 127.0.0.1 by default. Personal / small private circle
    tool. Do NOT expose it on the public internet.

Process only your own audio, or audio you have permission to use,
for private purposes.
"""

import argparse
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse, unquote, quote

BASE_DIR = Path(__file__).resolve().parent

# Portable runtime: keep the Demucs model weights inside the package.
# Same rule as app.py - when backend/runtime/python/python.exe exists,
# TORCH_HOME and HF_HOME point inside backend/runtime (unless already
# set), so the htdemucs weights travel with the folder. demucs 4.1
# fetches them via huggingface_hub, so HF_HOME is the critical one.
_PORTABLE_RUNTIME_DIR = BASE_DIR / "runtime"
if (_PORTABLE_RUNTIME_DIR / "python" / "python.exe").is_file():
    for _var, _sub in (("TORCH_HOME", "torch_home"),
                       ("HF_HOME", "hf_home")):
        _cache_dir = _PORTABLE_RUNTIME_DIR / _sub
        try:
            _cache_dir.mkdir(parents=True, exist_ok=True)
            os.environ.setdefault(_var, str(_cache_dir))
        except OSError:
            pass
    os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS", "1")

# 配布レイアウトでは本体は backend/ にあり、inbox/ と jobs/ は
# 1つ上の StemSeparator フォルダ直下が置き場所。それ以外の配置
# (backend/ でない場所に置かれた場合) では従来どおり同フォルダ。
DATA_DIR = BASE_DIR.parent if BASE_DIR.name == "backend" else BASE_DIR
JOBS_DIR = DATA_DIR / "jobs"
INBOX_DIR = DATA_DIR / "inbox"
# Sibling tool's download folder (read-only source for "already downloaded")
SIBLING_DOWNLOADS = DATA_DIR.parent / "web-tools-personal-downloader" / "downloads"

HOST = "127.0.0.1"
PORT = 8766
JOB_TIMEOUT = 3600  # demucs on CPU can be slow; allow up to 1 hour
MAX_UPLOAD_BYTES = 300 * 1024 * 1024  # 300 MB

ALLOWED_EXTS = {".mp3", ".wav", ".m4a", ".flac"}
STEMS = ("vocals", "drums", "bass", "other")
STEM_LABELS = {
    "vocals": "ボーカル",
    "drums": "ドラム",
    "bass": "ベース",
    "other": "その他",
    "karaoke": "カラオケ（ボーカルなし）",
}

MISSING_DEMUCS_MSG = (
    "demucs が見つかりません。StemSeparator フォルダの `setup.bat` を"
    "実行すると自動でセットアップされます。手動で入れた場合は "
    "`pip install demucs` を実行してから、サーバーを再起動してください"
    "（詳しくは README.md）。"
)
MISSING_FFMPEG_MSG = (
    "ffmpeg が見つかりません。MP3変換とカラオケ・ミックスに必要です。"
    "StemSeparator フォルダの `setup.bat` を実行すると自動で"
    "セットアップされます。手動で入れた場合は "
    "`winget install Gyan.FFmpeg` を実行し、"
    "新しいコマンドプロンプトでサーバーを起動し直してください（詳しくは README.md）。"
)

# ---------------------------------------------------------------------------
# Tool discovery
# ---------------------------------------------------------------------------

def find_demucs():
    """Return command prefix for demucs, or None."""
    if importlib.util.find_spec("demucs") is not None:
        return [sys.executable, "-m", "demucs"]
    exe = shutil.which("demucs")
    if exe:
        return [exe]
    return None


def find_ffmpeg():
    # Prefer the ffmpeg bundled by the auto setup (backend/runtime),
    # so the browser version also works entirely from the folder.
    bundled = BASE_DIR / "runtime" / "ffmpeg" / "ffmpeg.exe"
    if bundled.is_file():
        return str(bundled)
    return shutil.which("ffmpeg")


def tool_status():
    return {
        "demucs": find_demucs() is not None,
        "torch": importlib.util.find_spec("torch") is not None,
        "ffmpeg": find_ffmpeg() is not None,
    }


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def safe_filename(name, fallback="song"):
    name = Path(name or "").name
    stem = re.sub(r"[^A-Za-z0-9._-]+", "_", Path(name).stem).strip("._")[:80]
    suffix = Path(name).suffix.lower()
    return (stem or fallback) + suffix


def list_existing_files():
    """Audio files in inbox/ and the sibling downloader's downloads/.

    Returns a list of dicts with an opaque index id, display name, size.
    Paths themselves are never sent to the client or accepted back.
    """
    found = []
    seen = set()
    for root, label in ((INBOX_DIR, "inbox"), (SIBLING_DOWNLOADS, "ダウンロード済み")):
        if not root.is_dir():
            continue
        for path in sorted(root.rglob("*")):
            if path.is_file() and path.suffix.lower() in ALLOWED_EXTS:
                resolved = str(path.resolve())
                if resolved in seen:
                    continue
                seen.add(resolved)
                found.append({
                    "id": len(found),
                    "name": f"[{label}] {path.name}",
                    "size": path.stat().st_size,
                    "_path": path,
                })
    return found


def existing_file_by_id(file_id):
    try:
        idx = int(file_id)
    except (TypeError, ValueError):
        return None
    files = list_existing_files()
    if 0 <= idx < len(files):
        return files[idx]["_path"]
    return None


# ---------------------------------------------------------------------------
# Jobs
# ---------------------------------------------------------------------------

jobs = {}
jobs_lock = threading.Lock()


def set_job(job_id, **fields):
    with jobs_lock:
        jobs.setdefault(job_id, {}).update(fields)


def get_job(job_id):
    with jobs_lock:
        job = jobs.get(job_id)
        return dict(job) if job else None


def run_command(cmd, job_id, label, timeout=JOB_TIMEOUT):
    set_job(job_id, message=f"{label} を実行中です…（数分〜数十分かかることがあります）")
    proc = subprocess.run(
        cmd, capture_output=True, text=True, timeout=timeout,
        encoding="utf-8", errors="replace",
    )
    if proc.returncode != 0:
        tail = (proc.stderr or proc.stdout or "").strip().splitlines()
        detail = tail[-1] if tail else "詳細不明"
        raise RuntimeError(f"{label} に失敗しました: {detail}")
    return proc


def convert_to_mp3(ffmpeg, wav_path, job_id):
    mp3_path = wav_path.with_suffix(".mp3")
    if mp3_path.exists():
        return mp3_path
    proc = subprocess.run(
        [ffmpeg, "-y", "-i", str(wav_path), "-codec:a", "libmp3lame",
         "-q:a", "2", str(mp3_path)],
        capture_output=True, text=True, timeout=600,
        encoding="utf-8", errors="replace",
    )
    return mp3_path if proc.returncode == 0 and mp3_path.exists() else None


def do_job(job_id, source_path, original_name):
    set_job(job_id, status="running", message="準備中です…")
    try:
        demucs = find_demucs()
        if demucs is None:
            raise RuntimeError(MISSING_DEMUCS_MSG)
        ffmpeg = find_ffmpeg()

        job_dir = JOBS_DIR / job_id
        out_dir = job_dir / "separated"
        result_dir = job_dir / "result"
        result_dir.mkdir(parents=True, exist_ok=True)

        # Demucs: default model htdemucs -> vocals/drums/bass/other (wav)
        run_command(
            demucs + ["--out", str(out_dir), str(source_path)],
            job_id, "Demucs で分離中（ボーカル／ドラム／ベース／その他）",
        )

        stem_files = {}
        for stem in STEMS:
            candidates = sorted(out_dir.rglob(f"{stem}.wav"))
            if candidates:
                dest = result_dir / f"{stem}.wav"
                shutil.copyfile(candidates[0], dest)
                stem_files[stem] = dest
        if "vocals" not in stem_files:
            raise RuntimeError(
                "分離結果が見つかりませんでした。対応形式の音声ファイルか確認してください。"
            )

        outputs = []

        def add_output(key, wav_path):
            entry = {"stem": key, "label": STEM_LABELS.get(key, key),
                     "files": []}
            entry["files"].append({
                "format": "wav", "filename": wav_path.name,
                "url": f"/download/{job_id}/{wav_path.name}",
                "size": wav_path.stat().st_size,
            })
            if ffmpeg:
                mp3 = convert_to_mp3(ffmpeg, wav_path, job_id)
                if mp3:
                    entry["files"].append({
                        "format": "mp3", "filename": mp3.name,
                        "url": f"/download/{job_id}/{mp3.name}",
                        "size": mp3.stat().st_size,
                    })
            outputs.append(entry)

        for stem in STEMS:
            if stem in stem_files:
                add_output(stem, stem_files[stem])

        # Karaoke mix: drums + bass + other (everything except vocals)
        karaoke_sources = [stem_files[s] for s in ("drums", "bass", "other")
                           if s in stem_files]
        if ffmpeg and len(karaoke_sources) >= 2:
            set_job(job_id, message="カラオケ・ミックスを作成中です…")
            karaoke_wav = result_dir / "karaoke.wav"
            cmd = [ffmpeg, "-y"]
            for src in karaoke_sources:
                cmd += ["-i", str(src)]
            filt = "".join(f"[{i}:a]" for i in range(len(karaoke_sources)))
            filt += f"amix=inputs={len(karaoke_sources)}:duration=longest:normalize=0"
            cmd += ["-filter_complex", filt, str(karaoke_wav)]
            proc = subprocess.run(
                cmd, capture_output=True, text=True, timeout=600,
                encoding="utf-8", errors="replace",
            )
            if proc.returncode == 0 and karaoke_wav.exists():
                add_output("karaoke", karaoke_wav)

        # The original song, downloadable next to the stems - the same
        # rule as the app / CLI, whose <song>_stems folder also gets a
        # copy of the input file under its original name.
        try:
            orig_dest = result_dir / safe_filename(original_name)
            if not orig_dest.exists():
                shutil.copyfile(source_path, orig_dest)
            outputs.append({
                "stem": "original",
                "label": "元音源（オリジナル）",
                "files": [{
                    "format": orig_dest.suffix.lstrip(".").lower() or "audio",
                    "filename": orig_dest.name,
                    "url": f"/download/{job_id}/{orig_dest.name}",
                    "size": orig_dest.stat().st_size,
                }],
            })
        except Exception:
            pass  # the original is a bonus; never fail the job over it

        set_job(job_id, status="done", message="完了しました。",
                outputs=outputs)
    except subprocess.TimeoutExpired:
        set_job(job_id, status="error",
                message="タイムアウトしました。短い曲で試すか、GPU搭載PCで実行してください。")
    except RuntimeError as exc:
        set_job(job_id, status="error", message=str(exc))
    except Exception as exc:  # never kill the server
        set_job(job_id, status="error", message=f"予期しないエラー: {exc}")


def start_job(source_path, original_name):
    job_id = uuid.uuid4().hex[:12]
    job_dir = JOBS_DIR / job_id
    job_dir.mkdir(parents=True, exist_ok=True)
    stored = job_dir / ("input" + Path(original_name).suffix.lower())
    if Path(source_path).resolve() != stored.resolve():
        shutil.copyfile(source_path, stored)
    set_job(job_id, status="queued", message="開始しました。",
            original_name=original_name)
    threading.Thread(target=do_job, args=(job_id, stored, original_name),
                     daemon=True).start()
    return job_id


# ---------------------------------------------------------------------------
# Web UI (single page, Japanese, mobile friendly)
# ---------------------------------------------------------------------------

HTML = r"""<!DOCTYPE html>
<html lang="ja">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>個人用ステム分離ツール</title>
<style>
  * { box-sizing: border-box; }
  body { margin:0; font-family: system-ui, -apple-system, "Segoe UI", sans-serif;
         background:#111827; color:#f9fafb; }
  main { max-width:640px; margin:0 auto; padding:20px 16px 48px; }
  h1 { font-size:1.35rem; margin:8px 0 4px; }
  p.lead { color:#d1d5db; font-size:.95rem; line-height:1.6; }
  .warn { background:#78350f; color:#fef3c7; border-radius:10px;
          padding:10px 12px; font-size:.88rem; line-height:1.6; margin:12px 0; display:none; }
  .note { background:#1f2937; border:1px solid #374151; border-radius:10px;
          padding:10px 12px; font-size:.85rem; color:#d1d5db; line-height:1.6; margin:12px 0; }
  label { display:block; font-weight:600; margin:18px 0 6px; }
  input[type=file], select { width:100%; padding:12px; border-radius:10px;
    border:1px solid #4b5563; background:#1f2937; color:#f9fafb; font-size:1rem; }
  button { width:100%; margin-top:22px; padding:14px; border:0; border-radius:10px;
           background:#2563eb; color:#fff; font-size:1.05rem; font-weight:700; cursor:pointer; }
  button:disabled { opacity:.5; }
  #status { margin-top:18px; font-size:.95rem; line-height:1.6; white-space:pre-wrap; }
  .stem { background:#1f2937; border:1px solid #374151; border-radius:10px;
          padding:12px; margin-top:12px; }
  .stem h3 { margin:0 0 8px; font-size:1rem; }
  .stem a { display:inline-block; margin:4px 6px 4px 0; padding:10px 14px;
            background:#059669; color:#fff; border-radius:8px;
            text-decoration:none; font-weight:700; font-size:.9rem; }
  progress { width:100%; height:14px; margin-top:10px; }
</style>
</head>
<body>
<main>
  <h1>個人用ステム分離ツール</h1>
  <p class="lead">曲のファイルをアップロードすると、このパソコンの中で Demucs が
  <strong>ボーカル</strong>・<strong>ドラム</strong>・<strong>ベース</strong>・<strong>その他</strong>
  の4パートに分離します。カラオケ（ボーカルなし）ミックスも作ります。</p>

  <div id="toolWarn" class="warn"></div>

  <div class="note">ご注意：自分の音源、または利用の許可がある音源の、私的利用に限って使ってください。
  処理はこのパソコンの中だけで行い、外部には送信しません。GPU搭載PCで1曲あたり数分、CPUのみだとかなり時間がかかります。</div>

  <form id="form">
    <label for="file">曲のファイル（mp3 / wav / m4a / flac）</label>
    <input type="file" id="file" accept=".mp3,.wav,.m4a,.flac,audio/*">

    <label for="existing">または、ダウンロード済み／inbox 内のファイルから選ぶ</label>
    <select id="existing"><option value="">（選択しない）</option></select>

    <button type="submit" id="go">分離を開始</button>
    <progress id="prog" value="0" max="100" style="display:none;"></progress>
  </form>

  <div id="status" role="status"></div>
  <div id="result"></div>
</main>
<script>
  const form = document.getElementById('form');
  const statusEl = document.getElementById('status');
  const resultEl = document.getElementById('result');
  const goBtn = document.getElementById('go');
  const prog = document.getElementById('prog');

  fetch('/api/status').then(r => r.json()).then(s => {
    const msgs = [];
    if (!s.demucs) msgs.push('demucs が見つかりません。pip install demucs を実行してサーバーを再起動してください。');
    if (!s.ffmpeg) msgs.push('ffmpeg が見つかりません。MP3変換とカラオケ作成に必要です。README.md の手順でインストールしてください。');
    if (msgs.length) {
      const w = document.getElementById('toolWarn');
      w.textContent = msgs.join('\n'); w.style.display = 'block';
    }
  }).catch(() => {});

  fetch('/api/existing').then(r => r.json()).then(list => {
    const sel = document.getElementById('existing');
    list.forEach(f => {
      const o = document.createElement('option');
      o.value = f.id; o.textContent = f.name + '（' + (f.size/1024/1024).toFixed(1) + ' MB）';
      sel.appendChild(o);
    });
  }).catch(() => {});

  function poll(jobId) {
    statusEl.textContent = '処理中です。曲の長さとPCの性能によっては数分〜数十分かかります…';
    const timer = setInterval(async () => {
      try {
        const j = await (await fetch('/api/job/' + jobId)).json();
        if (j.message) statusEl.textContent = j.message;
        if (j.status === 'done') {
          clearInterval(timer); goBtn.disabled = false;
          statusEl.textContent = '完了しました。';
          resultEl.innerHTML = j.outputs.map(o =>
            '<div class="stem"><h3>' + o.label + '</h3>' +
            o.files.map(f => '<a href="' + f.url + '">⬇ ' + f.format.toUpperCase() +
              '（' + (f.size/1024/1024).toFixed(1) + ' MB）</a>').join('') + '</div>'
          ).join('');
        } else if (j.status === 'error') {
          clearInterval(timer); goBtn.disabled = false;
          statusEl.textContent = 'エラー: ' + (j.message || '失敗しました。');
        }
      } catch (_) {}
    }, 2000);
  }

  form.addEventListener('submit', (e) => {
    e.preventDefault();
    resultEl.innerHTML = '';
    const file = document.getElementById('file').files[0];
    const existing = document.getElementById('existing').value;
    if (!file && existing === '') {
      statusEl.textContent = 'ファイルを選ぶか、既存ファイルを選択してください。';
      return;
    }
    goBtn.disabled = true;
    if (file) {
      // Upload with progress via XHR
      const fd = new FormData();
      fd.append('file', file);
      const xhr = new XMLHttpRequest();
      xhr.open('POST', '/api/upload');
      prog.style.display = 'block'; prog.value = 0;
      xhr.upload.onprogress = (ev) => {
        if (ev.lengthComputable) prog.value = Math.round(ev.loaded / ev.total * 100);
      };
      xhr.onload = () => {
        prog.style.display = 'none';
        let data = {};
        try { data = JSON.parse(xhr.responseText); } catch (_) {}
        if (xhr.status >= 200 && xhr.status < 300 && data.job_id) {
          poll(data.job_id);
        } else {
          goBtn.disabled = false;
          statusEl.textContent = 'エラー: ' + (data.error || '開始できませんでした。');
        }
      };
      xhr.onerror = () => {
        prog.style.display = 'none'; goBtn.disabled = false;
        statusEl.textContent = 'エラー: アップロードに失敗しました。';
      };
      statusEl.textContent = 'アップロード中…';
      xhr.send(fd);
    } else {
      fetch('/api/job-from-existing', {
        method: 'POST', headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({file_id: existing})
      }).then(async res => {
        const data = await res.json();
        if (!res.ok) throw new Error(data.error || '開始できませんでした。');
        poll(data.job_id);
      }).catch(err => {
        goBtn.disabled = false;
        statusEl.textContent = 'エラー: ' + err.message;
      });
    }
  });
</script>
</body>
</html>
"""

# ---------------------------------------------------------------------------
# Multipart parsing (stdlib only)
# ---------------------------------------------------------------------------

def parse_multipart(body, content_type):
    """Very small multipart/form-data parser. Returns {field: (filename, bytes)}."""
    m = re.search(r"boundary=(.+)", content_type or "")
    if not m:
        return {}
    boundary = m.group(1).strip().strip('"').encode()
    parts = {}
    for chunk in body.split(b"--" + boundary):
        chunk = chunk.strip(b"\r\n")
        if not chunk or chunk == b"--":
            continue
        if chunk.endswith(b"--"):
            chunk = chunk[:-2].rstrip(b"\r\n")
        head, sep, data = chunk.partition(b"\r\n\r\n")
        if not sep:
            continue
        head_text = head.decode("utf-8", "replace")
        name_m = re.search(r'name="([^"]+)"', head_text)
        if not name_m:
            continue
        file_m = re.search(r'filename="([^"]*)"', head_text)
        filename = file_m.group(1) if file_m else None
        if data.endswith(b"\r\n"):
            data = data[:-2]
        parts[name_m.group(1)] = (filename, data)
    return parts


# ---------------------------------------------------------------------------
# HTTP handler
# ---------------------------------------------------------------------------

class Handler(BaseHTTPRequestHandler):
    server_version = "StemSeparator/1.0"

    def log_message(self, fmt, *args):
        sys.stderr.write("[%s] %s\n" % (self.log_date_time_string(), fmt % args))

    def send_json(self, code, payload):
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        path = urlparse(self.path).path
        if path in ("/", "/index.html"):
            body = HTML.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        if path == "/api/status":
            self.send_json(200, tool_status())
            return
        if path == "/api/existing":
            listing = [{k: f[k] for k in ("id", "name", "size")}
                       for f in list_existing_files()]
            self.send_json(200, listing)
            return
        if path.startswith("/api/job/"):
            job = get_job(path.rsplit("/", 1)[-1])
            if job is None:
                self.send_json(404, {"error": "ジョブが見つかりません。"})
            else:
                self.send_json(200, job)
            return
        if path.startswith("/download/"):
            self.serve_download(path)
            return
        self.send_json(404, {"error": "not found"})

    def serve_download(self, path):
        parts = [unquote(p) for p in path.split("/") if p]
        if len(parts) != 3:
            self.send_json(404, {"error": "not found"})
            return
        _, job_id, filename = parts
        if not re.fullmatch(r"[A-Za-z0-9_-]+", job_id) or "/" in filename or "\\" in filename:
            self.send_json(400, {"error": "bad path"})
            return
        result_dir = (JOBS_DIR / job_id / "result").resolve()
        target = (result_dir / filename).resolve()
        if result_dir not in target.parents or not target.is_file():
            self.send_json(404, {"error": "ファイルが見つかりません。"})
            return
        data = target.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", "application/octet-stream")
        self.send_header(
            "Content-Disposition",
            f"attachment; filename*=UTF-8''{quote(target.name, safe='')}",
        )
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_POST(self):
        path = urlparse(self.path).path
        if path == "/api/upload":
            self.handle_upload()
            return
        if path == "/api/job-from-existing":
            self.handle_from_existing()
            return
        self.send_json(404, {"error": "not found"})

    def _check_demucs(self):
        if find_demucs() is None:
            self.send_json(503, {"error": MISSING_DEMUCS_MSG})
            return False
        return True

    def handle_upload(self):
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            length = 0
        if length <= 0:
            self.send_json(400, {"error": "ファイルが送られていません。"})
            return
        if length > MAX_UPLOAD_BYTES:
            self.send_json(413, {"error": "ファイルが大きすぎます（上限 300 MB）。"})
            return
        body = self.rfile.read(length)
        parts = parse_multipart(body, self.headers.get("Content-Type", ""))
        if "file" not in parts or not parts["file"][0]:
            self.send_json(400, {"error": "ファイルを選んでください。"})
            return
        filename, data = parts["file"]
        ext = Path(filename).suffix.lower()
        if ext not in ALLOWED_EXTS:
            self.send_json(400, {
                "error": "対応しているのは mp3 / wav / m4a / flac の音声ファイルだけです。"
            })
            return
        if not self._check_demucs():
            return
        job_id = uuid.uuid4().hex[:12]
        job_dir = JOBS_DIR / job_id
        job_dir.mkdir(parents=True, exist_ok=True)
        stored = job_dir / ("input" + ext)
        stored.write_bytes(data)
        original = safe_filename(filename)
        set_job(job_id, status="queued", message="開始しました。",
                original_name=original)
        threading.Thread(target=do_job, args=(job_id, stored, original),
                         daemon=True).start()
        self.send_json(202, {"job_id": job_id})

    def handle_from_existing(self):
        try:
            length = int(self.headers.get("Content-Length") or 0)
            payload = json.loads(self.rfile.read(length) or b"{}")
        except Exception:
            self.send_json(400, {"error": "リクエストの形式が正しくありません。"})
            return
        source = existing_file_by_id(payload.get("file_id"))
        if source is None:
            self.send_json(400, {"error": "選択されたファイルが見つかりません。一覧を再読み込みしてください。"})
            return
        if not self._check_demucs():
            return
        job_id = start_job(source, source.name)
        self.send_json(202, {"job_id": job_id})


def main():
    global HOST, PORT
    parser = argparse.ArgumentParser(description="Personal stem separator")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8766)
    args = parser.parse_args()
    HOST, PORT = args.host, args.port

    JOBS_DIR.mkdir(parents=True, exist_ok=True)
    INBOX_DIR.mkdir(parents=True, exist_ok=True)
    status = tool_status()
    print("=" * 60)
    print("個人用ステム分離ツール")
    print(f"  URL: http://{HOST}:{PORT}/")
    print(f"  demucs : {'OK' if status['demucs'] else '見つかりません (pip install demucs)'}")
    print(f"  torch  : {'OK' if status['torch'] else '見つかりません (demucs と一緒に入ります)'}")
    print(f"  ffmpeg : {'OK' if status['ffmpeg'] else '見つかりません (README.md 参照)'}")
    print("  ※ 127.0.0.1 のみで待ち受けます。公開インターネットには出さないでください。")
    print("  終了: Ctrl+C")
    print("=" * 60, flush=True)
    server = ThreadingHTTPServer((HOST, PORT), Handler)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n終了します。")


if __name__ == "__main__":
    main()
