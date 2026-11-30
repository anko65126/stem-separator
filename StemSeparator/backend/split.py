#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
ステム分離 CLI（GUIなし版） - app.py と処理本体を共有します。

使い方:
  python split.py <入力MP3等> [--settings settings.json]
                              [--preset two_split]
                              [--output-dir 出力先]
                              [--no-wav]

例:
  python split.py song.mp3
  python split.py song.mp3 --settings settings.json
  python split.py song.mp3 --preset four_split

settings.json の tracks で、Demucs の4ステム
(vocals / drums / bass / other) をどの出力トラックに入れるかを
決めます。複数ステムが入ったトラックは ffmpeg でミックスして
1つの MP3 になります。出力トラック数に合わせて .exo も生成
します（トラックごとに別レイヤー、開始位置は全て一致）。
"""

import argparse
import atexit
import sys
from pathlib import Path

# The portable (embeddable) Python does NOT put this script's folder
# on sys.path (its ._pth file fully controls sys.path), so add it
# explicitly - otherwise "import app" fails under the portable
# runtime even though it works under a regular Python install.
sys.path.insert(0, str(Path(__file__).resolve().parent))

import app as core

# AviUtl Lua ランチャ (StemSeparator.obj.lua) が二重起動防止のために
# 作るロックファイル。Lua から起動された場合も、直接実行した場合も、
# 終了時 (正常・エラー・例外を問わず atexit 経由) に必ず削除する。
LOCK_PATH = Path(__file__).resolve().parent / "stemseparator_running.lock"


def _remove_lock():
    try:
        LOCK_PATH.unlink(missing_ok=True)
    except OSError:
        pass


atexit.register(_remove_lock)


def main():
    parser = argparse.ArgumentParser(
        description="ステム分離 CLI（設定どおりのトラック分割 + .exo生成）")
    parser.add_argument("input", help="入力ファイル (mp3 / wav / m4a / flac)")
    parser.add_argument("--settings", default=None,
                        help="settings.json のパス"
                             "（既定: このフォルダの settings.json、"
                             "無ければデフォルト設定=2分割）")
    parser.add_argument("--preset", choices=sorted(core.PRESETS),
                        default=None,
                        help="プリセットで settings の tracks を上書きする")
    parser.add_argument("--output-dir", default=None,
                        help="出力先の親フォルダ"
                             "（既定: 入力ファイルの隣に <曲名>_stems）")
    parser.add_argument("--no-wav", action="store_true",
                        help="ズレ防止用 WAV を作らない")
    args = parser.parse_args()

    source = Path(args.input)
    if not source.is_file():
        print(f"エラー: 入力ファイルが見つかりません: {source}")
        return 1

    settings_path = (Path(args.settings) if args.settings
                     else core.SETTINGS_PATH)
    try:
        settings = core.load_settings(settings_path)
    except ValueError as exc:
        print(f"エラー: {exc}")
        return 1
    if args.preset:
        settings["tracks"] = core.preset_tracks(args.preset)
        settings["preset"] = args.preset
    if args.no_wav:
        settings["include_wav"] = False
    try:
        settings = core.validate_settings(settings)
    except ValueError as exc:
        print(f"エラー: {exc}")
        return 1

    out_dir = core.output_dir_for(source, chosen_dir=args.output_dir)
    print(f"入力     : {source}")
    print(f"出力先   : {out_dir}")
    print("トラック構成:")
    for track in settings["tracks"]:
        print(f"  {track['name']}.mp3 … {track['label']}"
              f"（{'+'.join(track['stems'])}）")

    try:
        outputs, exo_path = core.run_configured_separation(
            source, out_dir, settings,
            log=lambda msg: print(" ", msg),
            progress=lambda frac: None,
        )
    except Exception as exc:
        print(f"エラー: {exc}")
        return 1

    print("完了しました。出力ファイル:")
    for name, path in outputs:
        print(f"  {path}")
    print(f"  {exo_path}  ← AviUtl のタイムラインへドラッグ")
    return 0


if __name__ == "__main__":
    sys.exit(main())
