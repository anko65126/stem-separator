# StemSeparator — Stem Separator for AviUtl (Vocals / Accompaniment Split)
# StemSeparator — AviUtl向けステム分離（ボーカル／伴奏 分離）

---

# English

## What it does

Give it a song file (mp3, etc.) and it creates **two MP3s: vocals only, and everything else (the accompaniment)**.
It also writes an AviUtl layout file (.exo), so you can drag it onto the AviUtl timeline and the two tracks land on separate layers, aligned at the same start position.
The split is configurable per instrument (vocals / drums / bass / other) in the settings.
It ships as an **AviUtl script package**: drop the extracted folder into AviUtl's `script` folder and it appears in AviUtl's custom-object list.

![Workflow](StemSeparator/guide/images/02-flow.png)

> A detailed step-by-step guide (in Japanese) is in [StemSeparator/guide/GUIDE.md](StemSeparator/guide/GUIDE.md).
> Plain-text versions of these instructions are included in the `StemSeparator` folder: **unyo-memo.txt** (Japanese) and **OPERATION_MEMO_EN.txt** (English) — both open cleanly in Windows Notepad.

## Features

- Default 2-split: `vocals.mp3` + `no_vocals.mp3`, generated from the same source with matched length
- Generates an AviUtl `.exo` file so both tracks are placed on the timeline in one drag
- Per-instrument grouping in settings: presets for 2-split, 4-split (one file per instrument), karaoke + vocals, and drums-only / the rest; custom groupings are saved to `backend/settings.json`
- Also outputs WAV versions (48 kHz PCM) for frame-exact alignment when MP3 encoder delay matters
- AviUtl Lua launcher script, a Windows desktop app, a browser UI version, and a command-line version — all driving the same separation core
- Everything runs locally on your own PC — your audio files are never uploaded anywhere

## Installation (AviUtl script folder)

Installation is four steps.

1. On this GitHub page, click **Code → Download ZIP** and download the ZIP.
2. Unzip it. You get a single folder named `StemSeparator`.
3. Put that folder, as-is, into **AviUtl's script folder** (the `script` folder next to `aviutl.exe`).
4. Restart AviUtl. If "StemSeparator" appears in the custom-object list, installation is complete.

### One-time prerequisites (important)

Dropping the folder in is not enough to separate audio. On first use, the PC also needs **ffmpeg** and **Python + Demucs** installed (the separation model downloads automatically on the first run). Run the commands in Command Prompt, in this order.

1. Install **Python 3** from https://www.python.org/ — on the first installer screen, be sure to tick **"Add python.exe to PATH"**.
2. Install **ffmpeg**:

   ```bat
   winget install Gyan.FFmpeg
   ```

   Close and reopen Command Prompt afterwards.
3. Install **Demucs** (the AI model that does the separation).
   If you have an NVIDIA GPU, install the GPU build of PyTorch first — it is much faster:

   ```bat
   pip install torch torchaudio --index-url https://download.pytorch.org/whl/cu121
   pip install demucs
   ```

   Check whether the GPU is usable:

   ```bat
   python -c "import torch; print(torch.cuda.is_available())"
   ```

   `True` = GPU (fast). `False` = CPU (works, but slow). Without a GPU, `pip install demucs` alone is enough.

> The Lua script has NOT been verified on a real AviUtl installation yet (it follows the published AviUtl script parameter format).

## Usage

### From AviUtl (script)

- Place a StemSeparator object on the timeline, choose the input MP3 and a preset in its dialog, and tick "Run separation now".
- The separation itself is NOT done in Lua; the external program (`backend/split.py`) does it, launched in the background so AviUtl does not freeze.
- When it finishes, drag the generated `.exo` onto the timeline: vocals and accompaniment appear on separate layers, aligned. **Lua cannot add objects to the timeline directly, so this manual drag is required.**
- If a previous run was interrupted and "already running" is shown forever, delete `backend/stemseparator_running.lock` by hand. (Normally `split.py` deletes the lock itself when it exits.)

### Desktop app / browser / command line (same folder)

- Desktop app: double-click **`backend/start-app.bat`**.
- Browser version: double-click `backend/start.bat` — it opens http://127.0.0.1:8766/ .
- Command line: `python backend/split.py <input.mp3> --preset four_split`

(The tool runs on Python internally, but day-to-day use is just these double-clicks; no commands needed.)

### Basic usage (default 2-split)

1. Choose a song file (mp3 / wav / m4a / flac).
2. Leave the mode on the default ("track split per settings + .exo") and press the start button.
3. When it finishes, a `<song name>_stems` folder appears next to the original file, containing:
   - `vocals.mp3` — vocals only
   - `no_vocals.mp3` — everything else (accompaniment)
   - `<song name>_stems.exo` — the AviUtl layout file
   - WAV versions as well, for exact alignment (see the note below)

### Changing the split (settings)

In the app's settings tab ("トラック振り分け" / track assignment), you choose which output track each of Demucs' four stems (vocals / drums / bass / other) goes into. Stems assigned to the same track are mixed into a single MP3.

| Preset | Output |
|---|---|
| Vocals / rest (2-split) — default | vocals / everything else |
| Per instrument (4-split) | vocals / drums / bass / other |
| Karaoke + vocals | karaoke (no vocals) / vocals |
| Drums only / rest | drums / everything else |

Settings are saved to `backend/settings.json` (the canonical copy; the `settings.json` next to the Lua script is a reference copy), which you may also edit directly in Notepad (then use "reload settings.json" in the app).

### Using the result in AviUtl

![AviUtl timeline](StemSeparator/guide/images/03-aviutl-timeline.png)

1. Open your project in AviUtl.
2. Drag the generated **`<song name>_stems.exo`** onto the timeline.
3. Vocals and accompaniment appear on separate layers at the same start position (with a 3- or 4-split, that many layers appear).
4. **Mute the original song object** — otherwise it plays doubled with the separated tracks.
5. Adjust each layer's volume to taste (make the vocal stand out, mute it for karaoke, etc.).

> MP3 can shift very slightly at the head due to encoder delay. If you need exact alignment, use the WAV versions that are output alongside.
> The .exo file follows the published AviUtl object-file format (INI) and is automatically tested, but it has not been verified on a real AviUtl installation. No native AviUtl plugin (.auf) is included.

## How long it takes

| Environment | Per song (3–5 min) |
|---|---|
| With GPU (e.g. RTX 4060) | A few minutes |
| CPU only | Tens of minutes or more |

## Notes

- Use this **only with your own audio, or audio you have permission to use, for private use**. It is not a tool for distributing or publishing other people's music.
- All processing happens on your own PC. Audio files are never sent to an external server (except the one-time model download).
- The Demucs model itself is not included in this repository; it downloads automatically on first run.
- Please do not host this tool on a public server for unspecified users. To share it with friends, keep it inside a closed network such as your home LAN or Tailscale.

## Files

```
stem-separator-github/        (this repository; unzip gives you StemSeparator/)
  README.md                   This file
  StemSeparator/
    StemSeparator.obj.lua     AviUtl script entry (launcher)
    README.md                 Same as this file
    OPERATION_MEMO_EN.txt     Operation notes, English plain text (for Notepad)
    unyo-memo.txt               運用方法のテキスト版（メモ帳用・日本語）
    settings.json             Reference copy of the split settings
    backend/
      app.py                  Desktop app + core processing
      split.py                Command-line version (no GUI); also launched by the Lua script
      server.py               Browser version
      settings.json           Split / track assignment settings (canonical)
      requirements.txt        For pip (demucs)
      start-app.bat           Start the desktop app (double-click)
      start.bat               Start the browser version (double-click)
      build-exe.bat           Build an .exe (run on Windows; produces dist\StemSeparator.exe)
    guide/                    Detailed guide (GUIDE.md, in Japanese) and images
    inbox/                    Songs placed here also appear in the browser version's list
    jobs/                     Working folder for the browser version
```

## Credits

Separation uses [Demucs](https://github.com/facebookresearch/demucs), Meta's open-source model. Each library is under its own license.

---

# 日本語

## これは何？

曲のファイル（mp3など）を入れると、**ボーカルとそれ以外（伴奏）に分けた2つのMP3**を作ります。
AviUtl用の配置ファイル（.exo）も一緒に出るので、タイムラインへドラッグするだけで2つが別レイヤー・同じ位置に並びます。
分け方は設定で楽器ごと（ボーカル／ドラム／ベース／その他）に変更できます。
配布形態は **AviUtlスクリプトパッケージ**です。解凍したフォルダを AviUtl の `script` フォルダへ入れると、カスタムオブジェクト一覧に出てきます。

![使い方の流れ](StemSeparator/guide/images/02-flow.png)

> 詳しい手順書は [StemSeparator/guide/GUIDE.md](StemSeparator/guide/GUIDE.md)、テキスト版は `StemSeparator` フォルダ内の **unyo-memo.txt**（日本語）と **OPERATION_MEMO_EN.txt**（英語）にあります。どちらもメモ帳で開けます。

## 導入（AviUtl の script フォルダへ）

導入は4ステップです。

1. GitHubのこのページで **Code → Download ZIP** を押し、ZIPをダウンロードします。
2. ZIPを解凍します。`StemSeparator` というフォルダが1つ出てきます。
3. そのフォルダを、**AviUtl の script フォルダ**（`aviutl.exe` と同じ階層にある `script` フォルダ）の中へそのまま入れます。
4. AviUtlを再起動します。カスタムオブジェクトの一覧に「StemSeparator」が出てくれば導入完了です。

### 初回だけ別途必要なもの（大事）

フォルダを入れるだけでは分離は動きません。初回のみ、使うPCに **ffmpeg** と **Python + Demucs** のインストールが必要です（分離モデルは初回実行時に自動ダウンロードされます）。コマンドはコマンドプロンプトに入力します。

1. **Python 3** を https://www.python.org/ から入れます。
   インストール最初の画面で **「Add python.exe to PATH」** に必ずチェックを入れてください。
2. **ffmpeg** を入れます。

   ```bat
   winget install Gyan.FFmpeg
   ```

   終わったらコマンドプロンプトを開き直してください。
3. **Demucs**（分離を行うAIプログラム）を入れます。
   NVIDIA製GPUがある場合は、先にGPU版PyTorchを入れると大幅に速くなります。

   ```bat
   pip install torch torchaudio --index-url https://download.pytorch.org/whl/cu121
   pip install demucs
   ```

   GPUが使えるか確認：

   ```bat
   python -c "import torch; print(torch.cuda.is_available())"
   ```

   `True` ならGPU使用（速い）、`False` ならCPU動作（動きますが遅くなります）。
   GPUが無い場合は `pip install demucs` だけで大丈夫です。

> Luaスクリプトは AviUtl 実機での動作検証が未実施です（公開仕様のパラメータコメント形式には準拠）。

## 使い方

### AviUtlから（スクリプト）

- タイムラインで StemSeparator オブジェクトを置き、ダイアログで入力MP3とプリセットを選び、「分離を実行する」にチェックを入れます。
- 分離そのものはLuaではなく外部プログラム（`backend/split.py`）が行います。バックグラウンドで起動するので AviUtl は固まりません。
- 完了後、生成された `.exo` をタイムラインへドラッグすると、ボーカルとそれ以外が別レイヤー・同じ位置に並びます。**Luaからはタイムラインへ直接オブジェクトを追加できないため、この手動ドラッグは必要です。**
- 前回の実行が途中で止まって「already running（実行中）」と出続ける場合は、`backend/stemseparator_running.lock` を手で消してください（通常は `split.py` が終了時に自動で消します）。

### アプリ版／ブラウザ版／コマンド版（同じフォルダから）

- アプリ版: **`backend/start-app.bat` をダブルクリック**
- ブラウザ版: `backend/start.bat` をダブルクリックすると http://127.0.0.1:8766/ が開きます
- コマンド版: `python backend/split.py <入力MP3> --preset four_split`

※ 中身はPythonで動いていますが、日常の操作はこのバッチのダブルクリックだけです。コマンドを打つ必要はありません。

### 基本の使い方（デフォルト：2分割）

1. アプリで曲のファイル（mp3 / wav / m4a / flac）を選びます。
2. モードは「設定どおりのトラック分割 + .exo（既定）」のまま、「分離を開始」を押します。
3. 完了すると、元の曲の隣に `<曲名>_stems` フォルダができます。
   - `vocals.mp3` ＝ ボーカルだけ
   - `no_vocals.mp3` ＝ それ以外（伴奏）だけ
   - `<曲名>_stems.exo` ＝ AviUtl配置ファイル
   - ズレ防止用のWAV版も一緒に出ます（下の注意参照）

### 分け方を変える（設定）

アプリの「設定（トラック振り分け）」タブで、Demucsの4パート（ボーカル／ドラム／ベース／その他）をどの出力トラックに入れるか変更できます。同じトラックに入れたパートは混ざって1つのMP3になります。

| プリセット | 出力 |
|---|---|
| ボーカル/それ以外（2分割）※デフォルト | vocals / それ以外 |
| 楽器ごと（4分割） | ボーカル／ドラム／ベース／その他 |
| カラオケ+ボーカル | カラオケ（ボーカルなし）／ボーカル |
| ドラムだけ/残り | ドラム／残り全部 |

設定は `backend/settings.json` に保存されます（正本。Luaスクリプトと同じ階層の `settings.json` は参照用コピーです）。メモ帳で直接編集しても構いません（編集後はアプリで「settings.jsonを読み直す」）。

### AviUtlでの使い方（結果の配置）

![AviUtl タイムラインのイメージ](StemSeparator/guide/images/03-aviutl-timeline.png)

1. AviUtlで編集中のプロジェクトを開きます。
2. 出力された **`<曲名>_stems.exo`** をタイムラインへドラッグします。
3. ボーカルと伴奏が別レイヤー・同じ開始位置に並びます（3〜4分割の場合はその数だけ並びます）。
4. **元の曲はミュート**してください（分離した2つと二重に鳴ります）。
5. 歌を目立たせる／カラオケにする等、レイヤーごとに音量を調整して使います。

> MP3は仕組み上、頭がわずかにずれることがあります。厳密に合わせたい場合は一緒に出力されるWAV版を使ってください。
> .exo は公開形式（INI形式）に従って生成し自動テスト済みですが、AviUtl実機での読み込み検証は未実施です。ネイティブプラグイン（.auf）は含みません。

## 所要時間の目安

| 環境 | 1曲（3〜5分）あたり |
|---|---|
| GPUあり（例：RTX 4060） | 数分程度 |
| CPUのみ | 数十分〜それ以上 |

## 注意事項

- **自分の音源、または利用の許可がある音源の、私的利用に限って**使ってください。他人の曲を配布・公開するためのツールではありません。
- 処理は自分のパソコンの中だけで行います。曲のファイルが外部サーバーへ送られることはありません（初回のモデルダウンロードを除く）。
- Demucsのモデル本体はこのリポジトリに含まれません。初回実行時に自動でダウンロードされます。
- このツール自体を公開サーバーに設置して不特定多数に使わせる運用はしないでください。友達と使う場合は、自宅LANやTailscaleのような閉じた範囲でどうぞ。

## ファイル構成

```
stem-separator-github/        （このリポジトリ。解凍すると StemSeparator/ が出ます）
  README.md                   このファイル（GitHubの説明欄）
  StemSeparator/
    StemSeparator.obj.lua     AviUtl用スクリプト入口（ランチャ）
    README.md                 このファイルと同じ内容
    unyo-memo.txt               運用方法のテキスト版（メモ帳用・日本語）
    OPERATION_MEMO_EN.txt     Operation notes (English, plain text for Notepad)
    settings.json             分け方の設定（参照用コピー）
    backend/
      app.py                  アプリ版本体＋処理本体
      split.py                コマンド版（GUIなし）。Luaからも起動される
      server.py               ブラウザ版本体
      settings.json           分け方の設定（正本）
      requirements.txt        pip用（demucs）
      start-app.bat           アプリ版の起動（ダブルクリック）
      start.bat               ブラウザ版の起動（ダブルクリック）
      build-exe.bat           exe化用（Windows上で実行、dist\StemSeparator.exe）
    guide/                    詳しいガイド（GUIDE.md・日本語）と画像
    inbox/                    ここに置いた曲もブラウザ版の一覧に出ます
    jobs/                     ブラウザ版の作業フォルダ
```

## ライセンス・クレジット

分離処理には Meta のオープンソースモデル [Demucs](https://github.com/facebookresearch/demucs) を使用しています。各ライブラリのライセンスはそれぞれに従います。
