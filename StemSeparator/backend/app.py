#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
個人用ステム分離ツール - Windows アプリ版 (Tkinter GUI)

曲のファイル (mp3 / wav / m4a / flac) を Demucs で分離し、
AviUtl でそのままタイムラインに並べられる形で書き出す
デスクトップアプリ。モードは2つ:

  【既定】2分割MP3 + .exo モード (ユーザーの理想形)
    Demucs の2ステム分離 (--two-stems=vocals) で
    vocals (ボーカル) / no_vocals (それ以外・伴奏) に分け、
    両方を MP3 で書き出す。あわせて AviUtl オブジェクトファイル
    (.exo) を生成するので、それを編集中の AviUtl タイムラインへ
    ドラッグするだけで、2つの MP3 が別レイヤー・同じ開始フレーム
    に配置される。
    ※ MP3 にはエンコーダ遅延 (冒頭の無音に相当) が原理的にあり、
      デコーダによっては頭がわずかにずれることがある。その対策:
      (a) 2ファイルとも同じ WAV から同じ設定でエンコードし、
          apad + -t で長さを元 WAV と完全一致させる
      (b) ズレ防止用に WAV (PCM) 版も併せて書き出す (既定ON)
      厳密に合わせたい場合は WAV 版を使ってください。

  【詳細】4ステムWAV モード
    ボーカル / ドラム / ベース / その他 (+カラオケ) を
    48kHz (既定) / 44.1kHz, 16bit PCM WAV で書き出す。
    Demucs の WAV 出力は元々サンプル単位で位置がそろっており、
    ffmpeg 変換で全ステムの形式を統一する。

  共通: 出力フォルダは元ファイルの隣に「<曲名>_stems」を作り、
  フォルダ内に AviUtl用メモ.txt (各ファイルの役割と長さ) と
  元音源のコピー (元のファイル名のまま) を出す。
  ネイティブプラグイン (.auf/.aui) は作らない。.exo 経由が現実解。

設計:
  - GUI は Python 標準ライブラリの tkinter のみ。追加の GUI 依存なし
    (ドラッグ&ドロップは tkinterdnd2 がある場合だけ有効化し、
     無くてもファイル選択ボタンで問題なく使える)
  - 分離は server.py と同じく `python -m demucs` を外部プロセスで実行
  - このファイル単体で `python app.py --self-test` も実行できる
    (GUI を開かずに検査だけして終了する。ヘッドレス環境向け)

自分の音源、または利用の許可がある音源の、私的利用に限って
使ってください。公開インターネット向けのツールではありません。
"""

import argparse
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import threading
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent

# ---------------------------------------------------------------------------
# Portable runtime: keep the Demucs model weights inside the package
# ---------------------------------------------------------------------------
# When the bundled portable runtime (created by setup-runtime.ps1) is
# present next to this file, point the model caches at folders inside
# backend/runtime so the htdemucs weights live inside this package:
#   TORCH_HOME -> backend/runtime/torch_home  (torch.hub downloads)
#   HF_HOME    -> backend/runtime/hf_home     (huggingface_hub -
#                 demucs 4.1 fetches the HTDemucs weights from the
#                 Hugging Face hub, NOT from TORCH_HOME, so this is
#                 the one that actually matters)
# That makes the package fully self-contained: no model download on
# first use and nothing written to the user profile. Demucs runs as
# a subprocess (sys.executable -m demucs) and inherits this
# environment. Explicitly set variables always win.
# HF_HUB_DISABLE_SYMLINKS keeps downloaded weights as real files
# instead of symlinks, so the cache survives being zipped / copied.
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

ALLOWED_EXTS = {".mp3", ".wav", ".m4a", ".flac"}
STEMS = ("vocals", "drums", "bass", "other")
ALL_OUTPUTS = STEMS + ("karaoke",)
STEM_LABELS = {
    "vocals": "ボーカル",
    "no_vocals": "それ以外（伴奏）",
    "drums": "ドラム",
    "bass": "ベース",
    "other": "その他（ギター・ピアノなど）",
    "karaoke": "カラオケ（ボーカルなしミックス）",
    "exo": "AviUtl配置ファイル (.exo)",
}
TWO_STEMS = ("vocals", "no_vocals")
# Demucs writes its WAV stems at 44.1kHz; the 2-stem MP3s keep that rate
# so both files decode to the same length / start position.
TWO_STEM_SAMPLE_RATE = 44100
EXO_FPS_CHOICES = (30, 60)
DEFAULT_EXO_FPS = 30
# AviUtl projects are commonly 48kHz; 44.1kHz is the alternative.
SAMPLE_RATES = (48000, 44100)
DEFAULT_SAMPLE_RATE = 48000

MISSING_DEMUCS_MSG = (
    "demucs が見つかりません。StemSeparator フォルダの `setup.bat` を"
    "実行すると自動でセットアップされます（手動で入れる場合は "
    "`pip install demucs`。詳しくは README.md）。"
)
MISSING_FFMPEG_MSG = (
    "ffmpeg が見つかりません。WAV 変換に必要です。"
    "StemSeparator フォルダの `setup.bat` を実行すると自動で"
    "セットアップされます（手動で入れる場合は "
    "`winget install Gyan.FFmpeg`。詳しくは README.md）。"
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


def _bundled_tool(name):
    """ffmpeg/ffprobe bundled by the auto setup (backend/runtime/ffmpeg).

    The portable runtime is preferred so the tool works entirely
    from its folder - including when split.py is launched from
    AviUtl, whose PATH knows nothing about the runtime folder.
    """
    candidate = (Path(__file__).resolve().parent
                 / "runtime" / "ffmpeg" / (name + ".exe"))
    return str(candidate) if candidate.is_file() else None


def find_ffmpeg():
    return _bundled_tool("ffmpeg") or shutil.which("ffmpeg")


def find_ffprobe():
    return _bundled_tool("ffprobe") or shutil.which("ffprobe")


def cuda_available():
    try:
        import torch  # noqa: F401
        return bool(torch.cuda.is_available())
    except Exception:
        return False


# ---------------------------------------------------------------------------
# Command construction (pure functions - covered by --self-test)
# ---------------------------------------------------------------------------

def build_demucs_command(demucs_prefix, source_path, work_out_dir, device=None):
    """Demucs command: WAV output for the 4 stems (htdemucs default)."""
    cmd = list(demucs_prefix)
    if device:
        cmd += ["-d", str(device)]
    cmd += ["--out", str(work_out_dir), str(source_path)]
    return cmd


def build_convert_command(ffmpeg, src_path, dest_path, sample_rate=DEFAULT_SAMPLE_RATE):
    """Convert one stem to AviUtl-friendly WAV: PCM 16bit, fixed sample rate.

    Keeping codec / sample format / sample rate identical for every stem
    is what keeps them the same length and aligned in AviUtl.
    """
    if sample_rate not in SAMPLE_RATES:
        raise ValueError(f"対応していないサンプルレートです: {sample_rate}")
    return [
        ffmpeg, "-y",
        "-i", str(src_path),
        "-acodec", "pcm_s16le",
        "-ar", str(sample_rate),
        "-sample_fmt", "s16",
        str(dest_path),
    ]


def build_karaoke_command(ffmpeg, src_paths, dest_path,
                          sample_rate=DEFAULT_SAMPLE_RATE):
    """Mix drums+bass+other (everything except vocals) into karaoke.wav."""
    if sample_rate not in SAMPLE_RATES:
        raise ValueError(f"対応していないサンプルレートです: {sample_rate}")
    if len(src_paths) < 2:
        raise ValueError("カラオケ・ミックスには2つ以上のステムが必要です。")
    cmd = [ffmpeg, "-y"]
    for src in src_paths:
        cmd += ["-i", str(src)]
    filt = "".join(f"[{i}:a]" for i in range(len(src_paths)))
    filt += f"amix=inputs={len(src_paths)}:duration=longest:normalize=0"
    cmd += [
        "-filter_complex", filt,
        "-acodec", "pcm_s16le",
        "-ar", str(sample_rate),
        "-sample_fmt", "s16",
        str(dest_path),
    ]
    return cmd


SETTINGS_PATH = BASE_DIR / "settings.json"
TRACK_NAME_OK = set("abcdefghijklmnopqrstuvwxyz0123456789_+-")


def auto_track_name(stems):
    """Default file base name for a track from its stems."""
    stems = tuple(stems)
    if len(stems) == 1:
        return stems[0]
    if set(stems) == {"drums", "bass", "other"}:
        return "no_vocals"
    if set(stems) == {"vocals", "bass", "other"}:
        return "no_drums"
    return "+".join(stems)


def sanitize_track_name(name, stems):
    name = (name or "").strip().lower().replace(" ", "_")
    name = "".join(c for c in name if c in TRACK_NAME_OK).strip("_+-")
    return name or auto_track_name(stems)


def preset_tracks(preset):
    """Track layouts. Each stem appears in exactly one track."""
    if preset == "two_split":
        return [
            {"name": "vocals", "label": "ボーカル", "stems": ["vocals"]},
            {"name": "no_vocals", "label": "それ以外",
             "stems": ["drums", "bass", "other"]},
        ]
    if preset == "four_split":
        return [
            {"name": s, "label": STEM_LABELS[s], "stems": [s]}
            for s in STEMS
        ]
    if preset == "karaoke_plus_vocals":
        return [
            {"name": "karaoke", "label": "カラオケ（ボーカルなし）",
             "stems": ["drums", "bass", "other"]},
            {"name": "vocals", "label": "ボーカル", "stems": ["vocals"]},
        ]
    if preset == "drums_only_rest":
        return [
            {"name": "drums", "label": "ドラム", "stems": ["drums"]},
            {"name": "no_drums", "label": "ドラム以外",
             "stems": ["vocals", "bass", "other"]},
        ]
    raise ValueError(f"不明なプリセットです: {preset}")


PRESETS = {
    "two_split": "ボーカル/それ以外（2分割）",
    "four_split": "楽器ごと（4分割）",
    "karaoke_plus_vocals": "カラオケ+ボーカル",
    "drums_only_rest": "ドラムだけ/残り",
}


def default_settings():
    return {
        "version": 1,
        "preset": "two_split",
        "tracks": preset_tracks("two_split"),
        "include_wav": True,
        "fps": DEFAULT_EXO_FPS,
    }


def validate_settings(settings):
    """Normalize + validate a settings dict. Raises ValueError (Japanese).

    Rule: each of the 4 Demucs stems must be assigned to exactly
    one output track; track names are made filename-safe and unique.
    """
    if not isinstance(settings, dict):
        raise ValueError("settings.json の形式が正しくありません（オブジェクトが必要です）。")
    tracks_in = settings.get("tracks")
    if not tracks_in or not isinstance(tracks_in, list):
        raise ValueError("settings.json に tracks がありません。")
    seen_stems = []
    tracks = []
    used_names = set()
    for i, t in enumerate(tracks_in):
        if not isinstance(t, dict):
            raise ValueError(f"tracks[{i}] の形式が正しくありません。")
        stems = [s for s in (t.get("stems") or []) if s in STEMS]
        if not stems:
            continue
        name = sanitize_track_name(t.get("name"), stems)
        base, n = name, 2
        while name in used_names:
            name = f"{base}_{n}"
            n += 1
        used_names.add(name)
        seen_stems += stems
        tracks.append({
            "name": name,
            "label": str(t.get("label") or auto_track_name(stems)),
            "stems": stems,
        })
    if sorted(seen_stems) != sorted(STEMS):
        raise ValueError(
            "4ステム（vocals/drums/bass/other）は、それぞれちょうど1つの"
            "出力トラックに入れてください。未割当または重複があります: "
            + ", ".join(seen_stems))
    fps = settings.get("fps", DEFAULT_EXO_FPS)
    if fps not in EXO_FPS_CHOICES:
        fps = DEFAULT_EXO_FPS
    return {
        "version": 1,
        "preset": settings.get("preset", "custom"),
        "tracks": tracks,
        "include_wav": bool(settings.get("include_wav", True)),
        "fps": int(fps),
    }


def load_settings(path=None):
    """Load settings.json; default settings when the file is absent."""
    path = Path(path) if path else SETTINGS_PATH
    if not path.is_file():
        return default_settings()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:
        raise ValueError(f"settings.json が読めませんでした: {exc}")
    return validate_settings(data)


def save_settings(settings, path=None):
    path = Path(path) if path else SETTINGS_PATH
    normalized = validate_settings(settings)
    path.write_text(json.dumps(normalized, ensure_ascii=False, indent=2)
                    + "\n", encoding="utf-8")
    return path


def build_track_mp3_command(ffmpeg, src_paths, dest_path, duration_seconds,
                            sample_rate=TWO_STEM_SAMPLE_RATE):
    """One output track -> one MP3. Multiple stems are mixed with
    ffmpeg amix first; length is pinned with apad + -t (see
    build_mp3_aligned_command for why)."""
    src_paths = [str(p) for p in src_paths]
    if len(src_paths) == 1:
        return build_mp3_aligned_command(ffmpeg, src_paths[0], dest_path,
                                         duration_seconds,
                                         sample_rate=sample_rate)
    if duration_seconds is None or duration_seconds <= 0:
        raise ValueError("MP3化には元の長さ（秒）が必要です。")
    cmd = [ffmpeg, "-y"]
    for src in src_paths:
        cmd += ["-i", src]
    filt = "".join(f"[{i}:a]" for i in range(len(src_paths)))
    filt += (f"amix=inputs={len(src_paths)}:duration=longest:"
             f"normalize=0,apad[mx]")
    cmd += [
        "-filter_complex", filt,
        "-map", "[mx]",
        "-codec:a", "libmp3lame", "-q:a", "2",
        "-ar", str(sample_rate),
        "-t", f"{duration_seconds:.6f}",
        str(dest_path),
    ]
    return cmd


def build_track_wav_command(ffmpeg, src_paths, dest_path,
                            sample_rate=DEFAULT_SAMPLE_RATE):
    """One output track -> one PCM WAV (mixing when multiple stems)."""
    src_paths = [str(p) for p in src_paths]
    if len(src_paths) == 1:
        return build_convert_command(ffmpeg, src_paths[0], dest_path,
                                     sample_rate)
    cmd = [ffmpeg, "-y"]
    for src in src_paths:
        cmd += ["-i", src]
    filt = "".join(f"[{i}:a]" for i in range(len(src_paths)))
    filt += f"amix=inputs={len(src_paths)}:duration=longest:normalize=0"
    cmd += [
        "-filter_complex", filt,
        "-acodec", "pcm_s16le",
        "-ar", str(sample_rate),
        "-sample_fmt", "s16",
        str(dest_path),
    ]
    return cmd


def build_mp3_command(ffmpeg, wav_path, mp3_path):
    return [
        ffmpeg, "-y",
        "-i", str(wav_path),
        "-codec:a", "libmp3lame", "-q:a", "2",
        str(mp3_path),
    ]


def build_demucs_two_stems_command(demucs_prefix, source_path,
                                   work_out_dir, device=None):
    """Demucs 2-stem command: vocals / no_vocals only (faster, and
    exactly the ボーカル vs それ以外 split the user wants)."""
    cmd = list(demucs_prefix)
    if device:
        cmd += ["-d", str(device)]
    cmd += ["--two-stems=vocals",
            "--out", str(work_out_dir), str(source_path)]
    return cmd


def build_mp3_aligned_command(ffmpeg, wav_path, mp3_path, duration_seconds,
                              sample_rate=TWO_STEM_SAMPLE_RATE):
    """Encode MP3 keeping both stems the exact same length.

    MP3 frame padding / encoder delay can otherwise make the decoded
    length (and apparent start) differ slightly between files. Encoding
    BOTH stems from their WAVs with identical settings, plus
    `apad` + `-t <WAV duration>`, pins the output length to the WAV's,
    so vocals.mp3 and no_vocals.mp3 start and end together. The LAME
    tag written by libmp3lame also carries gapless delay/padding info
    for decoders that honour it. For sample-exact work, use the WAV
    versions that are written alongside.
    """
    if duration_seconds is None or duration_seconds <= 0:
        raise ValueError("MP3化には元の長さ（秒）が必要です。")
    return [
        ffmpeg, "-y",
        "-i", str(wav_path),
        "-af", "apad",
        "-codec:a", "libmp3lame", "-q:a", "2",
        "-ar", str(sample_rate),
        "-t", f"{duration_seconds:.6f}",
        str(mp3_path),
    ]


# ---------------------------------------------------------------------------
# AviUtl .exo generation (pure functions - covered by --self-test)
#
# .exo is AviUtl ExEdit's object file: an INI-style text file.
#   [exedit]            project header (size / rate / length / audio)
#   [0]                 object 0: start / end (1-based frames), layer
#   [0.0]               the media object itself (_name=音声ファイル, file=)
#   [0.1]               playback filter (_name=標準再生)
# Dragging the .exo onto an AviUtl timeline places the objects at the
# stored start frame / layers. Japanese AviUtl writes .exo in CP932
# (Shift-JIS), so we write CP932 too.
# NOTE: verified only as INI structure in tests - no real AviUtl here.
# ---------------------------------------------------------------------------

def frames_for_duration(duration_seconds, fps=DEFAULT_EXO_FPS):
    """Length in AviUtl frames (1-based end frame)."""
    import math
    if duration_seconds is None or duration_seconds <= 0:
        return 1
    return max(1, int(math.ceil(duration_seconds * fps)))


def exo_path_for(output_dir, source_path):
    return Path(output_dir) / f"{Path(source_path).stem}_stems.exo"


def _exo_audio_object(index, layer, end_frame, media_path):
    return [
        f"[{index}]",
        "start=1",
        f"end={end_frame}",
        f"layer={layer}",
        "group=1",
        "overlay=1",
        "audio=1",
        f"[{index}.0]",
        "_name=音声ファイル",
        "再生位置=0.00",
        "再生速度=100.0",
        "ループ再生=0",
        "動画ファイルと連携=0",
        f"file={media_path}",
        f"[{index}.1]",
        "_name=標準再生",
        "音量=100.0",
        "左右=0.0",
    ]


def build_exo_text_multi(media_paths, duration_seconds,
                         fps=DEFAULT_EXO_FPS, width=1920, height=1080,
                         audio_rate=TWO_STEM_SAMPLE_RATE):
    """.exo with one audio object per media file: object i goes to
    layer i+1, and every object starts at frame 1 (all aligned)."""
    media_paths = list(media_paths)
    if not media_paths:
        raise ValueError(".exo には1つ以上のメディアが必要です。")
    end_frame = frames_for_duration(duration_seconds, fps)
    lines = [
        "[exedit]",
        f"width={width}",
        f"height={height}",
        f"rate={fps}",
        "scale=1",
        f"length={end_frame}",
        f"audio_rate={audio_rate}",
        "audio_ch=2",
    ]
    for i, media in enumerate(media_paths):
        lines += _exo_audio_object(i, i + 1, end_frame,
                                   str(Path(media).resolve()))
    return "\n".join(lines) + "\n"


def build_exo_text(vocals_mp3, no_vocals_mp3, duration_seconds,
                   fps=DEFAULT_EXO_FPS, width=1920, height=1080,
                   audio_rate=TWO_STEM_SAMPLE_RATE):
    """Minimal .exo placing vocals.mp3 (layer 1) and no_vocals.mp3
    (layer 2), both starting at frame 1."""
    return build_exo_text_multi([vocals_mp3, no_vocals_mp3],
                                duration_seconds, fps=fps, width=width,
                                height=height, audio_rate=audio_rate)


def write_exo_file_multi(exo_path, media_paths, duration_seconds,
                         fps=DEFAULT_EXO_FPS, width=1920, height=1080,
                         audio_rate=TWO_STEM_SAMPLE_RATE):
    text = build_exo_text_multi(media_paths, duration_seconds,
                                fps=fps, width=width, height=height,
                                audio_rate=audio_rate)
    try:
        Path(exo_path).write_text(text, encoding="cp932")
    except (UnicodeEncodeError, LookupError):
        # Paths with characters outside CP932: fall back so the file
        # is still produced (AviUtl on JP Windows normally uses CP932).
        Path(exo_path).write_text(text, encoding="cp932", errors="replace")
    return Path(exo_path)


def write_exo_file(exo_path, vocals_mp3, no_vocals_mp3, duration_seconds,
                   fps=DEFAULT_EXO_FPS, width=1920, height=1080,
                   audio_rate=TWO_STEM_SAMPLE_RATE):
    return write_exo_file_multi(exo_path, [vocals_mp3, no_vocals_mp3],
                                duration_seconds, fps=fps, width=width,
                                height=height, audio_rate=audio_rate)


# ---------------------------------------------------------------------------
# Output layout (pure functions - covered by --self-test)
# ---------------------------------------------------------------------------

def output_dir_for(source_path, chosen_dir=None):
    """<曲名>_stems folder next to the source, or inside the chosen dir."""
    source = Path(source_path)
    folder_name = f"{source.stem}_stems"
    base = Path(chosen_dir) if chosen_dir else source.resolve().parent
    return base / folder_name


def stem_output_path(output_dir, stem):
    """Fixed ASCII file names so they line up nicely in AviUtl."""
    return Path(output_dir) / f"{stem}.wav"


def _files_identical(path_a, path_b):
    """True when both files exist and have identical contents."""
    try:
        a, b = Path(path_a), Path(path_b)
        if a.stat().st_size != b.stat().st_size:
            return False
        with a.open("rb") as fa, b.open("rb") as fb:
            while True:
                chunk_a = fa.read(1024 * 256)
                chunk_b = fb.read(1024 * 256)
                if chunk_a != chunk_b:
                    return False
                if not chunk_a:
                    return True
    except OSError:
        return False


def copy_original_into_output(source_path, output_dir):
    """Copy the original song into the output folder, next to the stems.

    Everything for one song then lives in the single <曲名>_stems
    folder: separated tracks, .exo, memo, and the original itself.
    Keeps the original file name. If a file with that name is already
    in the output folder: identical content -> reuse it as-is;
    different content -> fall back to <曲名>_original<拡張子>
    (then _original2, _original3, ...). If the source already lives
    in the output folder, nothing is copied. Returns the Path of the
    original inside output_dir, or None when the copy failed.
    """
    source = Path(source_path)
    output_dir = Path(output_dir)
    dest = output_dir / source.name
    try:
        if dest.exists() and source.resolve() == dest.resolve():
            return dest
    except OSError:
        pass
    if dest.exists():
        if _files_identical(source, dest):
            return dest
        n = 1
        while True:
            suffix = "_original" if n == 1 else f"_original{n}"
            candidate = output_dir / f"{source.stem}{suffix}{source.suffix}"
            if not candidate.exists():
                dest = candidate
                break
            if _files_identical(source, candidate):
                return candidate
            n += 1
    try:
        shutil.copyfile(source, dest)
    except OSError:
        return None
    return dest


def format_duration(seconds):
    if seconds is None:
        return "不明"
    seconds = int(round(seconds))
    return f"{seconds // 60}:{seconds % 60:02d}（{seconds}秒）"


def wav_duration_seconds(path):
    """Duration of a WAV file via stdlib wave; None if unreadable."""
    try:
        import wave
        with wave.open(str(path), "rb") as wf:
            rate = wf.getframerate()
            if rate:
                return wf.getnframes() / float(rate)
    except Exception:
        pass
    return None


def write_aviutl_memo(output_dir, source_path, outputs, sample_rate,
                      duration_seconds, original_copy=None):
    """AviUtl用メモ.txt - what each file is, and how to use them."""
    lines = [
        "AviUtl 用メモ",
        "=" * 40,
        f"元ファイル : {Path(source_path).name}",
        f"形式       : WAV / PCM 16bit / {sample_rate}Hz",
        f"長さ       : {format_duration(duration_seconds)}",
        "",
        "使い方:",
        "  下の WAV を全部まとめて AviUtl のタイムラインへドラッグし、",
        "  全レイヤーの開始位置を同じ場所にそろえてください。",
        "  全ステムは同じ長さ・同じサンプルレートで書き出してあるので、",
        "  開始位置さえそろえればズレません。",
        "  使わないパートはレイヤーごとミュート／削除してください。",
        "",
        "ファイル一覧:",
    ]
    for stem, path in outputs:
        lines.append(f"  {path.name:<14} … {STEM_LABELS.get(stem, stem)}")
    if original_copy is not None:
        lines.append(f"  {Path(original_copy).name:<14} … 元音源のコピー")
    lines += [
        "",
        "※ 自分の音源／許可のある音源の私的利用専用です。",
    ]
    memo_path = Path(output_dir) / "AviUtl用メモ.txt"
    memo_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return memo_path


# ---------------------------------------------------------------------------
# Separation pipeline (GUI-independent; callbacks for log / progress)
# ---------------------------------------------------------------------------

class CancelledError(RuntimeError):
    pass


def _run_streaming(cmd, log, register_process, is_cancelled):
    """Run a command, streaming combined output lines to log()."""
    proc = subprocess.Popen(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True, encoding="utf-8", errors="replace",
    )
    register_process(proc)
    try:
        if proc.stdout is not None:
            for line in proc.stdout:
                line = line.rstrip()
                if line:
                    log(line)
                if is_cancelled():
                    proc.terminate()
                    raise CancelledError("キャンセルされました。")
        returncode = proc.wait()
    finally:
        register_process(None)
    if is_cancelled():
        raise CancelledError("キャンセルされました。")
    if returncode != 0:
        raise RuntimeError(f"コマンドが失敗しました (終了コード {returncode}): "
                           + " ".join(str(c) for c in cmd[:3]) + " ...")
    return returncode


def _run_quiet(cmd):
    proc = subprocess.run(cmd, capture_output=True, text=True,
                          encoding="utf-8", errors="replace", timeout=1800)
    if proc.returncode != 0:
        tail = (proc.stderr or proc.stdout or "").strip().splitlines()
        detail = tail[-1] if tail else "詳細不明"
        raise RuntimeError(f"変換に失敗しました: {detail}")
    return proc


def run_separation(source_path, output_dir, selected_stems,
                   sample_rate=DEFAULT_SAMPLE_RATE, make_mp3=False,
                   log=lambda msg: None, progress=lambda frac: None,
                   register_process=lambda proc: None,
                   is_cancelled=lambda: False):
    """Separate source_path into output_dir. Returns [(stem, Path), ...].

    selected_stems: subset of ALL_OUTPUTS ("karaoke" allowed).
    All exported WAVs go through build_convert_command, so every stem
    has identical codec / sample rate and stays sample-aligned.
    """
    source = Path(source_path)
    if source.suffix.lower() not in ALLOWED_EXTS:
        raise RuntimeError("対応しているのは mp3 / wav / m4a / flac です。")
    demucs = find_demucs()
    if demucs is None:
        raise RuntimeError(MISSING_DEMUCS_MSG)
    ffmpeg = find_ffmpeg()
    if ffmpeg is None:
        raise RuntimeError(MISSING_FFMPEG_MSG)

    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    work_dir = output_dir / "_demucs_work"
    if work_dir.exists():
        shutil.rmtree(work_dir, ignore_errors=True)
    work_dir.mkdir(parents=True, exist_ok=True)

    # Stems Demucs must produce: selected ones, plus drums/bass/other
    # whenever karaoke is requested.
    needed = {s for s in selected_stems if s in STEMS}
    if "karaoke" in selected_stems:
        needed |= {"drums", "bass", "other"}

    device = "cuda" if cuda_available() else None
    log(f"Demucs で分離を開始します（デバイス: {device or 'cpu'}）…")
    progress(0.05)
    cmd = build_demucs_command(demucs, source, work_dir, device=device)
    log("実行: " + " ".join(cmd))
    _run_streaming(cmd, log, register_process, is_cancelled)
    progress(0.6)

    raw = {}
    for stem in STEMS:
        candidates = sorted(work_dir.rglob(f"{stem}.wav"))
        if candidates:
            raw[stem] = candidates[0]
    if "vocals" in needed and "vocals" not in raw:
        raise RuntimeError("分離結果が見つかりませんでした。"
                           "対応形式の音声ファイルか確認してください。")

    outputs = []
    todo = [s for s in STEMS if s in selected_stems and s in raw]
    step_total = max(1, len(todo) + (1 if "karaoke" in selected_stems else 0))
    step = 0
    for stem in todo:
        dest = stem_output_path(output_dir, stem)
        log(f"{STEM_LABELS[stem]} を {sample_rate}Hz PCM WAV に変換中…")
        _run_quiet(build_convert_command(ffmpeg, raw[stem], dest, sample_rate))
        outputs.append((stem, dest))
        step += 1
        progress(0.6 + 0.35 * step / step_total)

    if "karaoke" in selected_stems:
        mix_srcs = [raw[s] for s in ("drums", "bass", "other") if s in raw]
        if len(mix_srcs) >= 2:
            dest = stem_output_path(output_dir, "karaoke")
            log("カラオケ（ボーカルなし）ミックスを作成中…")
            _run_quiet(build_karaoke_command(ffmpeg, mix_srcs, dest,
                                             sample_rate))
            outputs.append(("karaoke", dest))
        step += 1
        progress(0.6 + 0.35 * step / step_total)

    if make_mp3:
        for stem, wav_path in list(outputs):
            mp3_path = wav_path.with_suffix(".mp3")
            _run_quiet(build_mp3_command(ffmpeg, wav_path, mp3_path))
            log(f"{mp3_path.name} を作成しました。")

    duration = None
    if outputs:
        duration = wav_duration_seconds(outputs[0][1])
    original_copy = copy_original_into_output(source, output_dir)
    if original_copy is not None:
        log(f"元音源のコピーを出力フォルダに入れました: {original_copy.name}")
    memo = write_aviutl_memo(output_dir, source, outputs, sample_rate,
                             duration, original_copy=original_copy)
    log(f"メモを作成しました: {memo.name}")

    shutil.rmtree(work_dir, ignore_errors=True)
    progress(1.0)
    return outputs


def write_aviutl_memo_two_stem(output_dir, source_path, outputs,
                               exo_path, duration_seconds,
                               include_wav, original_copy=None):
    """AviUtl用メモ.txt for the default 2-stem MP3 + .exo mode."""
    lines = [
        "AviUtl 用メモ（2分割 MP3 + .exo）",
        "=" * 40,
        f"元ファイル : {Path(source_path).name}",
        f"長さ       : {format_duration(duration_seconds)}",
        "",
        "使い方:",
        "  1. 出力された .exo ファイルを、編集中の AviUtl の",
        "     タイムラインへドラッグしてください。",
        "  2. ボーカル (vocals.mp3) と それ以外 (no_vocals.mp3) が",
        "     別レイヤー・同じ開始フレームで並びます。",
        "  3. 片方をミュート／音量調整して使ってください。",
        "  4. 元の MP3 オブジェクトは削除するかミュートしてください",
        "     （二重に鳴ります）。",
        "",
        "MP3 のズレについて:",
        "  2つの MP3 は同じ WAV から同じ設定で、長さを元と完全一致",
        "  させて作っています。ただし MP3 のエンコーダ遅延の仕様上、",
        "  再生環境によっては頭がわずかにずれることがあります。",
        "  厳密に合わせたい場合は、併せて出力した WAV 版",
        "  (vocals.wav / no_vocals.wav) を使ってください。"
        if include_wav else
        "  厳密に合わせたい場合は「ズレ防止用 WAV も出す」を ON にして"
        "再実行してください。",
        "",
        "ファイル一覧:",
        f"  {Path(exo_path).name:<28} … AviUtl 配置ファイル（これをドラッグ）",
    ]
    for stem, path in outputs:
        lines.append(f"  {path.name:<28} … {STEM_LABELS.get(stem, stem)}")
    if original_copy is not None:
        lines.append(f"  {Path(original_copy).name:<28} … 元音源のコピー")
    lines += ["", "※ 自分の音源／許可のある音源の私的利用専用です。"]
    memo_path = Path(output_dir) / "AviUtl用メモ.txt"
    memo_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return memo_path


def run_two_stem_separation(source_path, output_dir,
                            fps=DEFAULT_EXO_FPS, include_wav=True,
                            log=lambda msg: None,
                            progress=lambda frac: None,
                            register_process=lambda proc: None,
                            is_cancelled=lambda: False):
    """Default mode: vocals / no_vocals as MP3 + an .exo file.

    Returns (outputs, exo_path) where outputs is [(stem, Path), ...]
    for the MP3s (and WAVs when include_wav is on).
    """
    source = Path(source_path)
    if source.suffix.lower() not in ALLOWED_EXTS:
        raise RuntimeError("対応しているのは mp3 / wav / m4a / flac です。")
    demucs = find_demucs()
    if demucs is None:
        raise RuntimeError(MISSING_DEMUCS_MSG)
    ffmpeg = find_ffmpeg()
    if ffmpeg is None:
        raise RuntimeError(MISSING_FFMPEG_MSG)

    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    work_dir = output_dir / "_demucs_work"
    if work_dir.exists():
        shutil.rmtree(work_dir, ignore_errors=True)
    work_dir.mkdir(parents=True, exist_ok=True)

    device = "cuda" if cuda_available() else None
    log(f"Demucs 2ステム分離を開始します（デバイス: {device or 'cpu'}）…")
    progress(0.05)
    cmd = build_demucs_two_stems_command(demucs, source, work_dir,
                                         device=device)
    log("実行: " + " ".join(cmd))
    _run_streaming(cmd, log, register_process, is_cancelled)
    progress(0.6)

    raw = {}
    for stem in TWO_STEMS:
        candidates = sorted(work_dir.rglob(f"{stem}.wav"))
        if candidates:
            raw[stem] = candidates[0]
    if len(raw) != len(TWO_STEMS):
        raise RuntimeError(
            "2ステムの分離結果（vocals / no_vocals）が見つかりませんでした。"
            "対応形式の音声ファイルか確認してください。")

    # Both MP3s are pinned to this one duration so they stay aligned.
    duration = wav_duration_seconds(raw["vocals"])
    if duration is None:
        duration = wav_duration_seconds(raw["no_vocals"])

    outputs = []
    for i, stem in enumerate(TWO_STEMS):
        dest = Path(output_dir) / f"{stem}.mp3"
        log(f"{STEM_LABELS[stem]} を MP3 に変換中…")
        _run_quiet(build_mp3_aligned_command(
            ffmpeg, raw[stem], dest, duration,
            sample_rate=TWO_STEM_SAMPLE_RATE))
        outputs.append((stem, dest))
        progress(0.65 + 0.15 * (i + 1))
        if include_wav:
            wav_dest = Path(output_dir) / f"{stem}.wav"
            _run_quiet(build_convert_command(
                ffmpeg, raw[stem], wav_dest, DEFAULT_SAMPLE_RATE))
            outputs.append((stem, wav_dest))
            log(f"ズレ防止用 WAV も作成しました: {wav_dest.name}")

    exo_path = exo_path_for(output_dir, source)
    write_exo_file(exo_path, Path(output_dir) / "vocals.mp3",
                   Path(output_dir) / "no_vocals.mp3", duration, fps=fps)
    log(f"AviUtl 配置ファイルを作成しました: {exo_path.name}")
    progress(0.95)

    original_copy = copy_original_into_output(source, output_dir)
    if original_copy is not None:
        log(f"元音源のコピーを出力フォルダに入れました: {original_copy.name}")
    memo = write_aviutl_memo_two_stem(output_dir, source, outputs,
                                      exo_path, duration, include_wav,
                                      original_copy=original_copy)
    log(f"メモを作成しました: {memo.name}")
    shutil.rmtree(work_dir, ignore_errors=True)
    progress(1.0)
    return outputs, exo_path


def write_aviutl_memo_configured(output_dir, source_path, outputs,
                                 exo_path, duration_seconds, settings,
                                 original_copy=None):
    lines = [
        "AviUtl 用メモ（設定どおりのトラック分割 + .exo）",
        "=" * 40,
        f"元ファイル : {Path(source_path).name}",
        f"長さ       : {format_duration(duration_seconds)}",
        f"プリセット : {settings.get('preset', 'custom')}",
        "",
        "トラック構成:",
    ]
    for track in settings["tracks"]:
        stem_names = "+".join(track["stems"])
        lines.append(f"  {track['name']}.mp3 … {track['label']}"
                     f"（{stem_names}）")
    lines += [
        "",
        "使い方:",
        "  1. .exo ファイルを編集中の AviUtl のタイムラインへドラッグ。",
        "  2. 各トラックが別レイヤー・同じ開始フレームで並びます。",
        "  3. 使わないトラックはミュート／音量調整して使ってください。",
        "  4. 元の MP3 オブジェクトは削除するかミュートしてください。",
        "",
        "MP3 のズレについて: 全トラックを同じ長さにそろえて作成して",
        "いますが、厳密に合わせたい場合は WAV 版を使ってください。",
        "",
        "ファイル一覧:",
        f"  {Path(exo_path).name} … AviUtl 配置ファイル（これをドラッグ）",
    ]
    for stem, path in outputs:
        lines.append(f"  {path.name} … {stem}")
    if original_copy is not None:
        lines.append(f"  {Path(original_copy).name} … 元音源のコピー")
    lines += ["", "※ 自分の音源／許可のある音源の私的利用専用です。"]
    memo_path = Path(output_dir) / "AviUtl用メモ.txt"
    memo_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return memo_path


def run_configured_separation(source_path, output_dir, settings,
                              log=lambda msg: None,
                              progress=lambda frac: None,
                              register_process=lambda proc: None,
                              is_cancelled=lambda: False):
    """Settings-driven pipeline shared by the GUI and split.py CLI.

    Runs a full 4-stem Demucs separation, then mixes stems into the
    output tracks exactly as settings["tracks"] says, writing one
    MP3 (and optionally one WAV) per track plus an .exo whose object
    count / layers follow the track count.
    Returns (outputs, exo_path); outputs is [(track_name, Path), ...].
    """
    settings = validate_settings(settings)
    source = Path(source_path)
    if source.suffix.lower() not in ALLOWED_EXTS:
        raise RuntimeError("対応しているのは mp3 / wav / m4a / flac です。")
    demucs = find_demucs()
    if demucs is None:
        raise RuntimeError(MISSING_DEMUCS_MSG)
    ffmpeg = find_ffmpeg()
    if ffmpeg is None:
        raise RuntimeError(MISSING_FFMPEG_MSG)

    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    work_dir = output_dir / "_demucs_work"
    if work_dir.exists():
        shutil.rmtree(work_dir, ignore_errors=True)
    work_dir.mkdir(parents=True, exist_ok=True)

    device = "cuda" if cuda_available() else None
    log(f"Demucs で4ステム分離を開始します（デバイス: {device or 'cpu'}）…")
    progress(0.05)
    cmd = build_demucs_command(demucs, source, work_dir, device=device)
    log("実行: " + " ".join(cmd))
    _run_streaming(cmd, log, register_process, is_cancelled)
    progress(0.55)

    raw = {}
    for stem in STEMS:
        candidates = sorted(work_dir.rglob(f"{stem}.wav"))
        if candidates:
            raw[stem] = candidates[0]
    missing = [s for s in STEMS if s not in raw]
    if missing:
        raise RuntimeError("分離結果が見つかりませんでした: "
                           + ", ".join(missing))

    duration = wav_duration_seconds(raw["vocals"])
    tracks = settings["tracks"]
    outputs = []
    media_for_exo = []
    for i, track in enumerate(tracks):
        srcs = [raw[s] for s in track["stems"]]
        dest = Path(output_dir) / f"{track['name']}.mp3"
        log(f"トラック「{track['label']}」({track['name']}.mp3) を作成中…")
        _run_quiet(build_track_mp3_command(
            ffmpeg, srcs, dest, duration,
            sample_rate=TWO_STEM_SAMPLE_RATE))
        outputs.append((track["name"], dest))
        media_for_exo.append(dest)
        if settings["include_wav"]:
            wav_dest = Path(output_dir) / f"{track['name']}.wav"
            _run_quiet(build_track_wav_command(ffmpeg, srcs, wav_dest))
            outputs.append((track["name"], wav_dest))
        progress(0.55 + 0.35 * (i + 1) / max(1, len(tracks)))

    exo_path = exo_path_for(output_dir, source)
    write_exo_file_multi(exo_path, media_for_exo, duration,
                         fps=settings["fps"])
    log(f"AviUtl 配置ファイルを作成しました: {exo_path.name}"
        f"（{len(media_for_exo)}トラック）")
    original_copy = copy_original_into_output(source, output_dir)
    if original_copy is not None:
        log(f"元音源のコピーを出力フォルダに入れました: {original_copy.name}")
    memo = write_aviutl_memo_configured(output_dir, source, outputs,
                                        exo_path, duration, settings,
                                        original_copy=original_copy)
    log(f"メモを作成しました: {memo.name}")
    shutil.rmtree(work_dir, ignore_errors=True)
    progress(1.0)
    return outputs, exo_path


# ---------------------------------------------------------------------------
# Self test (headless; never opens the GUI, exits 0 even without demucs)
# ---------------------------------------------------------------------------

def self_test():
    ok = True

    def check(label, condition, detail=""):
        nonlocal ok
        mark = "OK " if condition else "NG "
        if not condition:
            ok = False
        print(f"[{mark}] {label}" + (f" - {detail}" if detail else ""))

    print("=== ステム分離アプリ セルフテスト ===")

    demucs = find_demucs()
    print(f"demucs : {'見つかりました ' + ' '.join(demucs) if demucs else '見つかりません（この状態でもセルフテストは正常終了します）'}")
    ffmpeg = find_ffmpeg()
    print(f"ffmpeg : {ffmpeg if ffmpeg else '見つかりません（WAV変換に必要です）'}")

    # Output path naming
    src = Path("/music") / "テスト曲.mp3" if os.name != "nt" else Path(r"C:\music\テスト曲.mp3")
    out = output_dir_for(src)
    check("出力フォルダ名", out.name == "テスト曲_stems", str(out))
    check("出力フォルダの場所", out.parent == src.resolve().parent or
          str(out.parent).endswith("music"), str(out.parent))
    chosen = output_dir_for(src, chosen_dir=Path("/out") if os.name != "nt" else Path(r"C:\out"))
    check("出力先指定時のフォルダ名", chosen.name == "テスト曲_stems"
          and chosen.parent.name == "out", str(chosen))
    check("ステムファイル名", stem_output_path(out, "vocals").name == "vocals.wav"
          and stem_output_path(out, "karaoke").name == "karaoke.wav")

    # Demucs command construction
    prefix = demucs or [sys.executable, "-m", "demucs"]
    dcmd = build_demucs_command(prefix, src, out / "_demucs_work")
    check("Demucsコマンド", str(src) in dcmd and "--out" in dcmd,
          " ".join(dcmd))
    dcmd_cuda = build_demucs_command(prefix, src, out, device="cuda")
    check("Demucsコマンド (cuda)", "-d" in dcmd_cuda and "cuda" in dcmd_cuda)

    # Sample-rate conversion args (AviUtl: 48kHz default, 44.1kHz option)
    ff = ffmpeg or "ffmpeg"
    c48 = build_convert_command(ff, "in.wav", "vocals.wav", 48000)
    check("変換コマンド 48kHz PCM",
          "48000" in c48 and "pcm_s16le" in c48 and "s16" in c48,
          " ".join(c48))
    c44 = build_convert_command(ff, "in.wav", "vocals.wav", 44100)
    check("変換コマンド 44.1kHz PCM", "44100" in c44 and "pcm_s16le" in c44)
    try:
        build_convert_command(ff, "in.wav", "x.wav", 22050)
        check("不正なサンプルレートを拒否", False)
    except ValueError:
        check("不正なサンプルレートを拒否", True)

    # Karaoke mix command
    kcmd = build_karaoke_command(ff, ["drums.wav", "bass.wav", "other.wav"],
                                 "karaoke.wav", 48000)
    check("カラオケコマンド", "amix=inputs=3:duration=longest:normalize=0"
          in " ".join(kcmd) and "48000" in kcmd, " ".join(kcmd))

    # --- Settings / presets / script-mode -------------------------------
    import tempfile
    for preset, label in PRESETS.items():
        try:
            s = validate_settings({"preset": preset,
                                   "tracks": preset_tracks(preset)})
            check(f"プリセット {preset}",
                  sorted(sum((t["stems"] for t in s["tracks"]), []))
                  == sorted(STEMS), label)
        except ValueError as exc:
            check(f"プリセット {preset}", False, str(exc))
    dflt = validate_settings(load_settings(
        Path(tempfile.gettempdir()) / "no-such-settings-xyz.json"))
    check("デフォルト設定=2分割",
          [t["name"] for t in dflt["tracks"]] == ["vocals", "no_vocals"]
          and dflt["tracks"][1]["stems"] == ["drums", "bass", "other"])
    check("自動トラック名",
          auto_track_name(["drums", "bass", "other"]) == "no_vocals"
          and auto_track_name(["bass", "other"]) == "bass+other"
          and auto_track_name(["vocals", "bass", "other"]) == "no_drums")
    try:
        validate_settings({"tracks": [
            {"name": "a", "stems": ["vocals"]},
            {"name": "b", "stems": ["vocals", "drums"]}]})
        check("重複割当を拒否", False)
    except ValueError:
        check("重複割当を拒否", True)

    mix_cmd = build_track_mp3_command(
        ff, ["drums.wav", "bass.wav"], "drums+bass.mp3", 95.0)
    check("トラックミックスMP3コマンド",
          "amix=inputs=2" in " ".join(mix_cmd)
          and "apad" in " ".join(mix_cmd)
          and "95.000000" in mix_cmd, " ".join(mix_cmd))

    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        spath = td / "settings.json"
        save_settings({"preset": "four_split",
                       "tracks": preset_tracks("four_split")}, spath)
        loaded = load_settings(spath)
        check("settings.json 保存/読込",
              len(loaded["tracks"]) == 4
              and loaded["tracks"][1]["name"] == "drums")
        # .exo follows the track count (3 tracks here)
        media = [td / "vocals.mp3", td / "drums.mp3",
                 td / "bass+other.mp3"]
        exo3 = td / "multi.exo"
        write_exo_file_multi(exo3, media, 60.0, fps=30)
        import configparser as _cp
        p3 = _cp.ConfigParser(interpolation=None)
        p3.optionxform = str
        p3.read(exo3, encoding="cp932")
        objs = [s for s in p3.sections() if s.isdigit()]
        check(".exo 3トラック追従",
              len(objs) == 3
              and [p3[o].get("layer") for o in objs] == ["1", "2", "3"]
              and all(p3[o].get("start") == "1" for o in objs)
              and p3["2.0"].get("file") == str(media[2].resolve()))

    # --- Default mode: 2-stem MP3 + .exo --------------------------------
    tcmd = build_demucs_two_stems_command(prefix, src, out / "_demucs_work")
    check("Demucs 2ステムコマンド", "--two-stems=vocals" in tcmd
          and str(src) in tcmd, " ".join(tcmd))

    acmd = build_mp3_aligned_command(ff, "vocals.wav", "vocals.mp3", 95.0)
    check("長さ一致MP3コマンド", "apad" in acmd and "libmp3lame" in acmd
          and "95.000000" in acmd and "44100" in acmd, " ".join(acmd))

    check("フレーム数換算", frames_for_duration(95, 30) == 2850
          and frames_for_duration(95, 60) == 5700
          and frames_for_duration(None) == 1)

    # .exo generation + INI parse verification (no real AviUtl here)
    import configparser
    import tempfile
    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        exo = td / "テスト曲_stems.exo"
        v_mp3 = td / "vocals.mp3"
        n_mp3 = td / "no_vocals.mp3"
        write_exo_file(exo, v_mp3, n_mp3, 95.0, fps=30)
        parser = configparser.ConfigParser(interpolation=None)
        parser.optionxform = str
        read_ok = parser.read(exo, encoding="cp932")
        check(".exo がINIとして読める", bool(read_ok)
              and parser.get("exedit", "length") == "2850")
        obj_sections = [s for s in parser.sections()
                        if s.isdigit()]
        check(".exo オブジェクト数=2", len(obj_sections) == 2,
              ",".join(parser.sections()))
        if len(obj_sections) == 2:
            s0 = parser["0"]
            s1 = parser["1"]
            check(".exo 開始位置一致・終了一致",
                  s0.get("start") == "1" and s1.get("start") == "1"
                  and s0.get("end") == s1.get("end") == "2850")
            check(".exo レイヤーが別",
                  s0.get("layer") == "1" and s1.get("layer") == "2")
            check(".exo ファイル参照",
                  parser["0.0"].get("file") == str(v_mp3.resolve())
                  and parser["1.0"].get("file") == str(n_mp3.resolve()))
            check(".exo 音声オブジェクト構成",
                  parser["0.0"].get("_name") == "音声ファイル"
                  and parser["0.1"].get("_name") == "標準再生"
                  and parser["1.0"].get("_name") == "音声ファイル")
        check(".exo 出力パス名",
              exo_path_for(out, src).name == "テスト曲_stems.exo")

    # Memo generation in a temp folder
    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        fake = [(s, td / f"{s}.wav") for s in ("vocals", "drums")]
        memo = write_aviutl_memo(td, src, fake, 48000, 95)
        text = memo.read_text(encoding="utf-8")
        check("AviUtl用メモ.txt", memo.exists() and "vocals.wav" in text
              and "1:35" in text and "48000Hz" in text, str(memo))

    # Original-song copy into the output folder
    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        src_song = td / "テスト曲.mp3"
        src_song.write_bytes(b"original-bytes")
        out = td / "テスト曲_stems"
        out.mkdir()
        copied = copy_original_into_output(src_song, out)
        check("元音源コピー: 元の名前で入る",
              copied == out / "テスト曲.mp3"
              and copied.read_bytes() == b"original-bytes")
        again = copy_original_into_output(src_song, out)
        check("元音源コピー: 同一ファイルは再コピーしない",
              again == out / "テスト曲.mp3")
        (out / "テスト曲.mp3").write_bytes(b"different-bytes")
        suffixed = copy_original_into_output(src_song, out)
        check("元音源コピー: 別内容の同名は _original 付き",
              suffixed == out / "テスト曲_original.mp3"
              and suffixed.read_bytes() == b"original-bytes")

    print("=== セルフテスト終了:", "全て OK ===" if ok else "一部 NG ===")
    return 0


# ---------------------------------------------------------------------------
# GUI (tkinter imported lazily so --self-test works headless)
# ---------------------------------------------------------------------------

def create_root():
    """Tk root, with drag & drop only if tkinterdnd2 is available."""
    try:
        from tkinterdnd2 import TkinterDnD
        return TkinterDnD.Tk(), True
    except Exception:
        import tkinter as tk
        return tk.Tk(), False


class StemSeparatorApp:
    def __init__(self, root, has_dnd):
        import tkinter as tk
        from tkinter import filedialog, messagebox, ttk
        self.tk, self.ttk = tk, ttk
        self.filedialog, self.messagebox = filedialog, messagebox
        self.root = root
        self.has_dnd = has_dnd
        self.worker = None
        self.current_process = None
        self.cancel_flag = threading.Event()
        self.output_dir = None
        self.output_files = []

        root.title("個人用ステム分離ツール（AviUtl向け）")
        root.geometry("680x640")
        root.minsize(560, 520)

        self.file_var = tk.StringVar()
        self.outdir_var = tk.StringVar()
        # Default mode: settings-driven tracks (default settings are
        # exactly the 2-split the user wants). "two" is the quick
        # Demucs --two-stems shortcut, "detail" is 4-stem WAV.
        self.mode_var = tk.StringVar(value="custom")
        # Settings tab state: each stem -> output track number (1-4),
        # and per-track file base name / label.
        self.assign_vars = {s: tk.IntVar(value=1) for s in STEMS}
        self.track_name_vars = [tk.StringVar() for _ in range(4)]
        self.track_label_vars = [tk.StringVar() for _ in range(4)]
        self.settings_status_var = tk.StringVar(
            value="設定は settings.json に保存され、次回起動時に復元されます。")
        self.wav_too_var = tk.BooleanVar(value=True)
        self.fps_var = tk.IntVar(value=DEFAULT_EXO_FPS)
        self.rate_var = tk.IntVar(value=DEFAULT_SAMPLE_RATE)
        self.mp3_var = tk.BooleanVar(value=False)
        self.open_var = tk.BooleanVar(value=True)
        self.stem_vars = {s: tk.BooleanVar(value=True) for s in ALL_OUTPUTS}
        self.status_var = tk.StringVar(value="ファイルを選んでください。")

        pad = {"padx": 10, "pady": 4}
        notebook = ttk.Notebook(root)
        notebook.pack(fill="both", expand=True)
        main = tk.Frame(notebook)
        notebook.add(main, text="分離")
        self.settings_frame = tk.Frame(notebook)
        notebook.add(self.settings_frame, text="設定（トラック振り分け）")

        tk.Label(main, text="曲のファイル（mp3 / wav / m4a / flac）",
                 font=("", 11, "bold")).pack(anchor="w", **pad)
        row = tk.Frame(main)
        row.pack(fill="x", **pad)
        entry = tk.Entry(row, textvariable=self.file_var)
        entry.pack(side="left", fill="x", expand=True)
        tk.Button(row, text="ファイルを選ぶ",
                  command=self.pick_file).pack(side="left", padx=6)
        if has_dnd:
            try:
                from tkinterdnd2 import DND_FILES
                entry.drop_target_register(DND_FILES)
                entry.dnd_bind("<<Drop>>", self.on_drop)
                tk.Label(main, text="※ ファイルを上の欄へドラッグ&ドロップでも選べます。",
                         fg="#666").pack(anchor="w", padx=10)
            except Exception:
                pass

        tk.Label(main, text="出力先フォルダ（空欄なら元ファイルの隣に <曲名>_stems）",
                 font=("", 11, "bold")).pack(anchor="w", **pad)
        row2 = tk.Frame(main)
        row2.pack(fill="x", **pad)
        tk.Entry(row2, textvariable=self.outdir_var).pack(
            side="left", fill="x", expand=True)
        tk.Button(row2, text="フォルダを選ぶ",
                  command=self.pick_outdir).pack(side="left", padx=6)

        mode = tk.LabelFrame(main, text="モード")
        mode.pack(fill="x", **pad)
        tk.Radiobutton(
            mode, text="設定どおりのトラック分割 + .exo（既定）"
                       " - 「設定」タブの振り分けで出力。初期設定は"
                       "ボーカル/それ以外 の2分割MP3",
            variable=self.mode_var, value="custom").pack(anchor="w", padx=6)
        tk.Radiobutton(
            mode, text="クイック2分割 MP3 + .exo"
                       " - Demucs の --two-stems で速く2分割",
            variable=self.mode_var, value="two").pack(anchor="w", padx=6)
        two_opt = tk.Frame(mode)
        two_opt.pack(fill="x", padx=18, pady=2)
        tk.Checkbutton(two_opt, text="ズレ防止用 WAV も出す",
                       variable=self.wav_too_var).pack(side="left")
        tk.Label(two_opt, text=".exo のフレームレート:").pack(
            side="left", padx=(12, 2))
        tk.Radiobutton(two_opt, text="30fps", variable=self.fps_var,
                       value=30).pack(side="left")
        tk.Radiobutton(two_opt, text="60fps", variable=self.fps_var,
                       value=60).pack(side="left")
        tk.Radiobutton(
            mode, text="詳細: 4ステム WAV - ドラム/ベース等も個別に分ける",
            variable=self.mode_var, value="detail").pack(anchor="w", padx=6)

        opt = tk.LabelFrame(main, text="詳細モードのオプション（4ステムWAV）")
        opt.pack(fill="x", **pad)
        tk.Label(opt, text="書き出すパート:").grid(
            row=0, column=0, sticky="w", padx=6, pady=2)
        for i, stem in enumerate(ALL_OUTPUTS):
            tk.Checkbutton(opt, text=f"{stem}.wav（{STEM_LABELS[stem]}）",
                           variable=self.stem_vars[stem]).grid(
                row=0, column=1 + i, sticky="w", padx=2, pady=2)
        tk.Label(opt, text="サンプルレート（AviUtl用 WAV / PCM 16bit）:").grid(
            row=1, column=0, sticky="w", padx=6, pady=2)
        tk.Radiobutton(opt, text="48kHz（推奨）", variable=self.rate_var,
                       value=48000).grid(row=1, column=1, sticky="w")
        tk.Radiobutton(opt, text="44.1kHz", variable=self.rate_var,
                       value=44100).grid(row=1, column=2, sticky="w")
        tk.Checkbutton(opt, text="MP3 も一緒に作る",
                       variable=self.mp3_var).grid(
            row=2, column=0, columnspan=2, sticky="w", padx=6, pady=2)
        tk.Checkbutton(opt, text="完了したら出力フォルダを自動で開く",
                       variable=self.open_var).grid(
            row=2, column=2, columnspan=3, sticky="w", padx=6, pady=2)

        if find_demucs() is None:
            tk.Label(main, text="警告: " + MISSING_DEMUCS_MSG,
                     fg="#b45309", wraplength=640, justify="left").pack(
                anchor="w", **pad)
        if find_ffmpeg() is None:
            tk.Label(main, text="警告: " + MISSING_FFMPEG_MSG,
                     fg="#b45309", wraplength=640, justify="left").pack(
                anchor="w", **pad)

        btn_row = tk.Frame(main)
        btn_row.pack(fill="x", **pad)
        self.run_btn = tk.Button(btn_row, text="分離を開始",
                                 font=("", 12, "bold"),
                                 command=self.start)
        self.run_btn.pack(side="left", fill="x", expand=True)
        self.cancel_btn = tk.Button(btn_row, text="キャンセル",
                                    command=self.cancel, state="disabled")
        self.cancel_btn.pack(side="left", padx=6)

        self.progress = ttk.Progressbar(main, mode="determinate",
                                        maximum=100)
        self.progress.pack(fill="x", **pad)
        tk.Label(main, textvariable=self.status_var).pack(anchor="w", **pad)

        tk.Label(main, text="ログ", font=("", 11, "bold")).pack(anchor="w", **pad)
        self.log_text = tk.Text(main, height=10, state="disabled")
        self.log_text.pack(fill="both", expand=True, **pad)

        tk.Label(main, text="出力ファイル", font=("", 11, "bold")).pack(
            anchor="w", **pad)
        self.result_list = tk.Listbox(main, height=5)
        self.result_list.pack(fill="x", **pad)
        tk.Button(main, text="出力フォルダを開く",
                  command=self.open_output_folder).pack(**pad)

        self.build_settings_tab(self.settings_frame)
        self.load_settings_into_gui()

    # -- Settings tab -------------------------------------------------------
    def build_settings_tab(self, frame):
        tk = self.tk
        ttk = self.ttk
        pad = {"padx": 10, "pady": 4}
        tk.Label(frame, text="プリセット（ワンクリックで振り分けを切替）",
                 font=("", 11, "bold")).pack(anchor="w", **pad)
        prow = tk.Frame(frame)
        prow.pack(fill="x", **pad)
        for preset, label in PRESETS.items():
            tk.Button(prow, text=label,
                      command=lambda p=preset: self.apply_preset(p)
                      ).pack(side="left", padx=3)

        tk.Label(frame, text="各ステムをどの出力トラックに入れるか",
                 font=("", 11, "bold")).pack(anchor="w", **pad)
        grid = tk.Frame(frame)
        grid.pack(fill="x", **pad)
        tk.Label(grid, text="ステム").grid(row=0, column=0, sticky="w")
        tk.Label(grid, text="→ 出力トラック").grid(row=0, column=1,
                                                  sticky="w")
        for r, stem in enumerate(STEMS, start=1):
            tk.Label(grid, text=f"{stem}（{STEM_LABELS[stem]}）").grid(
                row=r, column=0, sticky="w", padx=4, pady=2)
            combo = ttk.Combobox(
                grid, textvariable=self.assign_vars[stem], width=8,
                values=[1, 2, 3, 4], state="readonly")
            combo.grid(row=r, column=1, sticky="w", padx=4, pady=2)

        tk.Label(frame, text="トラックのファイル名と表示名"
                             "（ファイル名は英小文字/数字/_/+/−、"
                             "空欄なら自動）",
                 font=("", 11, "bold")).pack(anchor="w", **pad)
        tgrid = tk.Frame(frame)
        tgrid.pack(fill="x", **pad)
        tk.Label(tgrid, text="トラック").grid(row=0, column=0)
        tk.Label(tgrid, text="ファイル名 (例: vocals)").grid(row=0, column=1)
        tk.Label(tgrid, text="表示名 (例: ボーカル)").grid(row=0, column=2)
        for i in range(4):
            tk.Label(tgrid, text=f"トラック{i + 1}").grid(
                row=i + 1, column=0, sticky="w", padx=4, pady=2)
            tk.Entry(tgrid, textvariable=self.track_name_vars[i],
                     width=18).grid(row=i + 1, column=1, padx=4, pady=2)
            tk.Entry(tgrid, textvariable=self.track_label_vars[i],
                     width=22).grid(row=i + 1, column=2, padx=4, pady=2)

        brow = tk.Frame(frame)
        brow.pack(fill="x", **pad)
        tk.Button(brow, text="設定を保存 (settings.json)",
                  command=self.save_settings_from_gui).pack(side="left",
                                                            padx=3)
        tk.Button(brow, text="settings.json を読み直す",
                  command=self.load_settings_into_gui).pack(side="left",
                                                            padx=3)
        tk.Label(frame, textvariable=self.settings_status_var,
                 wraplength=640, justify="left").pack(anchor="w", **pad)
        tk.Label(frame,
                 text="※ settings.json をメモ帳などで直接編集してから"
                      "「読み直す」を押しても反映されます。"
                      "CLI: python split.py <入力MP3> --settings settings.json"
                      " でも同じ設定で処理できます。",
                 fg="#666", wraplength=640, justify="left").pack(
            anchor="w", **pad)

    def apply_preset(self, preset):
        tracks = preset_tracks(preset)
        self._set_assignment_gui({"preset": preset, "tracks": tracks,
                                  "include_wav": True,
                                  "fps": DEFAULT_EXO_FPS})
        self.settings_status_var.set(
            f"プリセット「{PRESETS[preset]}」を反映しました。"
            "使う場合は「設定を保存」を押してください。")

    def _set_assignment_gui(self, settings):
        for i in range(4):
            self.track_name_vars[i].set("")
            self.track_label_vars[i].set("")
        for idx, track in enumerate(settings["tracks"][:4]):
            self.track_name_vars[idx].set(track.get("name", ""))
            self.track_label_vars[idx].set(track.get("label", ""))
            for stem in track["stems"]:
                if stem in self.assign_vars:
                    self.assign_vars[stem].set(idx + 1)
        if "include_wav" in settings:
            self.wav_too_var.set(bool(settings["include_wav"]))
        if settings.get("fps") in EXO_FPS_CHOICES:
            self.fps_var.set(int(settings["fps"]))

    def load_settings_into_gui(self):
        try:
            settings = load_settings(SETTINGS_PATH)
        except ValueError as exc:
            self.settings_status_var.set(f"設定の読み込みエラー: {exc}")
            return
        self._set_assignment_gui(settings)
        self.settings_status_var.set(
            f"設定を読み込みました（{SETTINGS_PATH.name}、"
            f"{len(settings['tracks'])}トラック）。")

    def settings_from_gui(self):
        groups = {}
        for stem in STEMS:
            track_no = int(self.assign_vars[stem].get())
            groups.setdefault(track_no, []).append(stem)
        tracks = []
        for track_no in sorted(groups):
            stems = groups[track_no]
            idx = track_no - 1
            name = (self.track_name_vars[idx].get()
                    if 0 <= idx < 4 else "")
            label = (self.track_label_vars[idx].get()
                     if 0 <= idx < 4 else "")
            tracks.append({
                "name": sanitize_track_name(name, stems),
                "label": label.strip() or auto_track_name(stems),
                "stems": stems,
            })
        return validate_settings({
            "preset": "custom",
            "tracks": tracks,
            "include_wav": bool(self.wav_too_var.get()),
            "fps": int(self.fps_var.get()),
        })

    def save_settings_from_gui(self):
        try:
            settings = self.settings_from_gui()
            save_settings(settings, SETTINGS_PATH)
        except ValueError as exc:
            self.messagebox.showwarning("設定エラー", str(exc))
            return
        self._set_assignment_gui(settings)
        self.settings_status_var.set(
            f"保存しました: {SETTINGS_PATH}（{len(settings['tracks'])}トラック）")

    # -- UI helpers ---------------------------------------------------------
    def pick_file(self):
        path = self.filedialog.askopenfilename(
            title="曲のファイルを選ぶ",
            filetypes=[("音声ファイル", "*.mp3 *.wav *.m4a *.flac"),
                       ("すべてのファイル", "*.*")])
        if path:
            self.file_var.set(path)

    def pick_outdir(self):
        path = self.filedialog.askdirectory(title="出力先フォルダを選ぶ")
        if path:
            self.outdir_var.set(path)

    def on_drop(self, event):
        data = (event.data or "").strip()
        # tkinterdnd2 gives "{path with spaces}" or space-separated paths
        if data.startswith("{"):
            path = data[1:data.find("}")] if "}" in data else data.strip("{}")
        else:
            path = data.split()[0] if data.split() else ""
        if path:
            self.file_var.set(path)

    def log(self, msg):
        def append():
            self.log_text.configure(state="normal")
            self.log_text.insert("end", str(msg) + "\n")
            self.log_text.see("end")
            self.log_text.configure(state="disabled")
        self.root.after(0, append)

    def set_progress(self, frac):
        self.root.after(0, lambda: self.progress.configure(
            value=max(0, min(100, frac * 100))))

    def register_process(self, proc):
        self.current_process = proc

    # -- Run / cancel -------------------------------------------------------
    def start(self):
        source = self.file_var.get().strip().strip('"')
        if not source or not Path(source).is_file():
            self.messagebox.showwarning("ファイル未選択",
                                        "曲のファイルを選んでください。")
            return
        if Path(source).suffix.lower() not in ALLOWED_EXTS:
            self.messagebox.showwarning(
                "形式エラー", "対応しているのは mp3 / wav / m4a / flac です。")
            return
        mode = self.mode_var.get()
        gui_settings = None
        if mode == "custom":
            try:
                gui_settings = self.settings_from_gui()
            except ValueError as exc:
                self.messagebox.showwarning("設定エラー", str(exc))
                return
        selected = [s for s in ALL_OUTPUTS if self.stem_vars[s].get()]
        if mode == "detail" and not selected:
            self.messagebox.showwarning("未選択",
                                        "書き出すパートを1つ以上選んでください。")
            return
        chosen = self.outdir_var.get().strip() or None
        out_dir = output_dir_for(source, chosen_dir=chosen)

        self.cancel_flag.clear()
        self.run_btn.configure(state="disabled")
        self.cancel_btn.configure(state="normal")
        self.result_list.delete(0, "end")
        self.output_files = []
        self.output_dir = out_dir
        self.status_var.set("分離中です…（数分〜数十分かかることがあります）")
        self.log(f"入力: {source}")
        self.log(f"出力先: {out_dir}")

        def worker():
            try:
                if mode == "custom":
                    outputs, exo_path = run_configured_separation(
                        source, out_dir, gui_settings,
                        log=self.log,
                        progress=self.set_progress,
                        register_process=self.register_process,
                        is_cancelled=self.cancel_flag.is_set,
                    )
                    self.root.after(
                        0, lambda: self.on_done(outputs, exo_path=exo_path))
                elif mode == "two":
                    outputs, exo_path = run_two_stem_separation(
                        source, out_dir,
                        fps=int(self.fps_var.get()),
                        include_wav=bool(self.wav_too_var.get()),
                        log=self.log,
                        progress=self.set_progress,
                        register_process=self.register_process,
                        is_cancelled=self.cancel_flag.is_set,
                    )
                    self.root.after(
                        0, lambda: self.on_done(outputs, exo_path=exo_path))
                else:
                    outputs = run_separation(
                        source, out_dir, selected,
                        sample_rate=int(self.rate_var.get()),
                        make_mp3=bool(self.mp3_var.get()),
                        log=self.log,
                        progress=self.set_progress,
                        register_process=self.register_process,
                        is_cancelled=self.cancel_flag.is_set,
                    )
                    self.root.after(0, lambda: self.on_done(outputs))
            except CancelledError:
                self.root.after(0, lambda: self.on_error("キャンセルされました。"))
            except Exception as exc:
                self.root.after(0, lambda e=str(exc): self.on_error(e))

        self.worker = threading.Thread(target=worker, daemon=True)
        self.worker.start()

    def cancel(self):
        self.cancel_flag.set()
        proc = self.current_process
        if proc is not None:
            try:
                proc.terminate()
            except Exception:
                pass
        self.status_var.set("キャンセルしています…")

    def on_done(self, outputs, exo_path=None):
        self.run_btn.configure(state="normal")
        self.cancel_btn.configure(state="disabled")
        if exo_path is not None:
            self.status_var.set("完了しました。出力された .exo を編集中の "
                                "AviUtl タイムラインへドラッグしてください。")
        else:
            self.status_var.set("完了しました。AviUtl のタイムラインへ "
                                "WAV をまとめてドラッグしてください。")
        self.output_files = [p for _, p in outputs]
        if exo_path is not None:
            self.result_list.insert(
                "end", f"{Path(exo_path).name}（{STEM_LABELS['exo']}）")
        for stem, path in outputs:
            self.result_list.insert("end", f"{path.name}（{STEM_LABELS[stem]}）")
        if self.output_dir:
            self.result_list.insert("end", "AviUtl用メモ.txt")
        if self.open_var.get():
            self.open_output_folder()

    def on_error(self, msg):
        self.run_btn.configure(state="normal")
        self.cancel_btn.configure(state="disabled")
        self.status_var.set("エラー: " + msg)
        self.log("エラー: " + msg)

    def open_output_folder(self):
        folder = self.output_dir
        if folder is None:
            source = self.file_var.get().strip()
            if source:
                chosen = self.outdir_var.get().strip() or None
                folder = output_dir_for(source, chosen_dir=chosen)
        if folder and Path(folder).is_dir():
            try:
                os.startfile(str(folder))  # Windows
            except AttributeError:
                subprocess.Popen(["xdg-open", str(folder)])
        else:
            self.messagebox.showinfo("出力フォルダ",
                                     "まだ出力フォルダがありません。")


def main():
    parser = argparse.ArgumentParser(description="個人用ステム分離ツール（アプリ版）")
    parser.add_argument("--self-test", action="store_true",
                        help="GUIを開かずに検査だけ実行して終了する")
    args = parser.parse_args()
    if args.self_test:
        return self_test()
    root, has_dnd = create_root()
    StemSeparatorApp(root, has_dnd)
    root.mainloop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
