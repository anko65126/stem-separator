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

## Which package to download: CPU or GPU

This tool is distributed as **two packages**. They are the same tool
with the same features and the same output quality - the only
difference is which PyTorch build the first-run auto setup installs,
that is, **speed, download size, and required hardware**:

| Package | For | Auto-setup download | Separation speed |
|---|---|---|---|
| **StemSeparator-CPU** | Any Windows PC | Several hundred MB | Slow (tens of minutes per song) |
| **StemSeparator-GPU** | PCs with an **NVIDIA GPU** | Several GB | Fast (a few minutes per song) |

- No NVIDIA GPU -> download the **CPU** package. (The GPU package's
  setup checks for an NVIDIA GPU and stops with an explanation if
  there is none.)
- Not sure -> the CPU package always works.

## Installation (AviUtl script folder)

Installation is four steps.

1. Download the ZIP for your PC from the two packages above: `StemSeparator-CPU.zip` or `StemSeparator-GPU.zip`.
2. Unzip it. You get a folder named `StemSeparator-CPU` (or `StemSeparator-GPU`); inside it is a folder named `StemSeparator`.
3. Put that inner `StemSeparator` folder, as-is, into **AviUtl's script folder** (the `script` folder next to `aviutl.exe`).
4. Restart AviUtl. If "StemSeparator" appears in the custom-object list, installation is complete. (It also appears in the animation-effect list — that is the "+" menu version, `StemSeparator.anm`.)

### First run: automatic setup (nothing to install by hand)

You do **not** need to install Python, Demucs or ffmpeg yourself.
The first time you run a separation — from AviUtl, or by double-clicking
`backend/start-app.bat` — if the runtime is not there yet, the
**auto setup** starts instead:

- It downloads a **portable runtime into the folder itself**
  (`backend/runtime/`): portable Python, Demucs + PyTorch (the build
  matching your package: CPU or GPU/CUDA), and ffmpeg. No
  administrator rights are needed, and nothing is installed
  system-wide.
- An internet connection is required for this one download: several
  hundred MB in total for the CPU package, several GB for the GPU
  package. Expect roughly 10–30 minutes depending on your connection
  (longer for the GPU package; this is an estimate, not a promise).
- When it finishes, `backend/runtime/SETUP_DONE.txt` is written, and
  from then on the tool runs **entirely from the folder** — you can
  move the whole folder (or your whole AviUtl folder) to another PC
  and it keeps working.
- The only other download is the Demucs model itself (~80 MB), which
  downloads automatically on the first separation run. After that,
  everything works offline.

You can also start the setup yourself at any time by double-clicking
**`setup.bat`** in the `StemSeparator` folder. Re-running it is safe:
components that are already present are skipped. If it fails (for
example the connection drops), fix the problem and run it again;
details are in `backend/runtime/setup.log`.

Note: which PyTorch build the auto setup installs is decided by
the package you downloaded (recorded in `backend/VARIANT.txt`):
the CPU package installs the CPU build (works anywhere, slow);
the GPU package installs the CUDA build (fast, NVIDIA GPU
required - the setup checks for one first and stops with an
explanation if there is none). The manual install below remains
an alternative either way.

### Alternative: manual install (advanced / GPU users)

Instead of the auto setup, you can install the prerequisites yourself;
the launchers then use your system Python. Run these in Command Prompt,
in this order.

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

If both a manual install and the portable runtime exist, the portable
runtime wins. To go back to your manual install, delete
`backend/runtime/`.

> The Lua script has NOT been verified on a real AviUtl installation yet (it follows the published AviUtl script parameter format).

## Usage

### From AviUtl (script)

- Place a StemSeparator object on the timeline, choose the input MP3 and a preset in its dialog, and tick "Run separation now".
- On the very first run, the auto setup window opens instead of separating (see "First run" above). When it finishes, tick "Run separation now" again.
- The separation itself is NOT done in Lua; the external program (`backend/split.py`) does it, launched in the background so AviUtl does not freeze.
- When it finishes, drag the generated `.exo` onto the timeline: vocals and accompaniment appear on separate layers, aligned. **Lua cannot add objects to the timeline directly, so this manual drag is required.**
- If a previous run was interrupted and "already running" is shown forever, delete `backend/stemseparator_running.lock` by hand. (Normally `split.py` deletes the lock itself when it exits.)

#### Plus-menu version (animation effect)

`StemSeparator.anm` is the same launcher as an **animation effect**, so it can be reached from the filter-effect "+" menu:

- On a video / image / text object: open its settings dialog, press "+", choose "Animation effect", then select "StemSeparator" in the effect's drop-down list.
- Or place it on its own: timeline right-click -> add media object -> add filter effect -> "Animation effect" -> "StemSeparator".
- In the effect's fields, choose the song file, pick a preset with the "Preset" slider (0 = two_split, 1 = four_split, 2 = karaoke_plus_vocals, 3 = drums_only_rest), and tick "Run separation now". Untick it once the job has started (if left ticked, a new job may start after the current one finishes, e.g. during a video export).
- **Why not on the song object itself?** AviUtl's specification does not allow it: an audio file object's "+" menu offers only the built-in audio filters (volume fade / audio delay / mono mixdown) — no Lua script of any kind can be attached to an audio object. A script also cannot read the file path of the object it is attached to (the `obj.*` variables in lua.txt have no source-file entry), which is why the song is chosen in the effect's own file field — pick the same file as your audio object.
- The effect never changes the host object's picture (it only launches the backend) and shows no progress display; the separated files appearing next to the song are the completion signal. The first-run auto setup and the lock-file behaviour are the same as the custom-object version.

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
   - `AviUtl用メモ.txt` — a short note (in Japanese) listing what each file is
   - the original song file itself — a copy under its original name, so everything for one song lives in this single folder

### Changing the split (settings)

In the app's settings tab ("トラック振り分け" / track assignment), you choose which output track each of Demucs' four stems (vocals / drums / bass / other) goes into. Stems assigned to the same track are mixed into a single MP3.

| Preset (number in the AviUtl scripts) | Output |
|---|---|
| 0 — Vocals / rest (2-split), default | vocals / everything else |
| 1 — Per instrument (4-split) | vocals / drums / bass / other |
| 2 — Karaoke + vocals | karaoke (no vocals) / vocals |
| 3 — Drums only / rest | drums / everything else |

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
- The portable runtime is not included in the download either; the auto setup creates it in `backend/runtime/` on your PC (that folder is per-machine — on a new PC, just run `setup.bat` again).
- Please do not host this tool on a public server for unspecified users. To share it with friends, keep it inside a closed network such as your home LAN or Tailscale.

## Files

```
stem-separator-github/        (this repository; unzip gives you StemSeparator/)
  README.md                   This file
  build-release.py            Builds the CPU/GPU release ZIPs into dist/ (for maintainers)
  StemSeparator/
    StemSeparator.obj.lua     AviUtl script entry (launcher)
    StemSeparator.anm         Same launcher as an animation effect ("+" menu version)
    setup.bat                 First-run auto setup (double-click; also launched automatically)
    README.md                 Same as this file
    OPERATION_MEMO_EN.txt     Operation notes, English plain text (for Notepad)
    unyo-memo.txt               運用方法のテキスト版（メモ帳用・日本語）
    settings.json             Reference copy of the split settings
    backend/
      app.py                  Desktop app + core processing
      split.py                Command-line version (no GUI); also launched by the Lua script
      server.py               Browser version
      settings.json           Split / track assignment settings (canonical)
      requirements.txt        For pip (demucs) - manual install only
      setup-runtime.ps1       Auto-setup script run by setup.bat
      VARIANT.txt             Package variant: "cpu" or "gpu" (read by the auto setup)
      runtime/                Portable runtime created by the auto setup (not in the download)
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

## ダウンロードは CPU版 / GPU版 どちら？

このツールは **2つのパッケージ** で配布しています。どちらも同じツールで、機能も出力の質も同じです。違うのは、初回の自動セットアップで入るPyTorchの版、つまり **速さ・ダウンロード量・必要なハードウェア** だけです。

| パッケージ | 向いているPC | 自動セットアップの量 | 分離の速さ |
|---|---|---|---|
| **StemSeparator-CPU**（CPU版） | どのWindows PCでも | 数百MB | 遅い（1曲あたり数十分〜） |
| **StemSeparator-GPU**（GPU版） | **NVIDIA製GPU** があるPC | 数GB | 速い（1曲あたり数分程度） |

- NVIDIA製GPUが無い → **CPU版** をダウンロードしてください（GPU版はセットアップ時にGPUが無いと説明を表示して止まります）。
- 迷ったら → CPU版なら必ず動きます。

## 導入（AviUtl の script フォルダへ）

導入は4ステップです。

1. 上の2つのパッケージから、自分のPCに合う方のZIPをダウンロードします：`StemSeparator-CPU.zip`（CPU版）または `StemSeparator-GPU.zip`（GPU版）。
2. ZIPを解凍します。`StemSeparator-CPU`（または `StemSeparator-GPU`）というフォルダが出てきて、その中に `StemSeparator` フォルダが入っています。
3. 内側の `StemSeparator` フォルダを、**AviUtl の script フォルダ**（`aviutl.exe` と同じ階層にある `script` フォルダ）の中へそのまま入れます。
4. AviUtlを再起動します。カスタムオブジェクトの一覧に「StemSeparator」が出てくれば導入完了です。（アニメーション効果の一覧にも同名で出ます。そちらが「＋」メニュー版 `StemSeparator.anm` です。）

### 初回だけ自動セットアップ（手動インストールは不要）

**Python・Demucs・ffmpeg を自分で入れる必要はありません。**
初めて分離を実行したとき（AviUtlから、または `backend/start-app.bat` のダブルクリックで）、ランタイムがまだ無ければ代わりに **自動セットアップ** が始まります。

- **ポータブルなランタイムをフォルダの中へ**（`backend/runtime/`）ダウンロードします：ポータブル版Python、Demucs + PyTorch（ダウンロードしたパッケージに合う版：CPU版またはGPU／CUDA版）、ffmpeg。管理者権限は不要で、PC全体へのインストールは行いません。
- この1回だけインターネット接続が必要です。ダウンロードはCPU版で合計数百MB、GPU版では数GBあります。回線によりますが **10〜30分程度**（GPU版はもう少しかかります）を見込んでください（あくまで目安です）。
- 終わると `backend/runtime/SETUP_DONE.txt` が作られ、それ以降は **フォルダの中だけで動作** します。フォルダ（AviUtlごと）を別のPCへ移してもそのまま使えます。
- もう1つだけ、Demucsのモデル本体（約80MB）が初回の分離実行時に自動でダウンロードされます。それが終われば、以後はオフラインでも使えます。

セットアップは `StemSeparator` フォルダの **`setup.bat`** をダブルクリックしても始められます。再実行しても安全で、済んだ分は飛ばされます。失敗した（回線が切れた等）場合は、原因を直してもう一度実行してください。詳細は `backend/runtime/setup.log` にあります。

なお、自動セットアップで入るPyTorchの版は、ダウンロードしたパッケージで決まります（`backend/VARIANT.txt` に記録）：CPU版パッケージではCPU版（どのPCでも動くが遅い）、GPU版パッケージではCUDA版（高速だがNVIDIA製GPUが必須。セットアップ時にGPUの有無を確認し、無ければ説明を表示して止まります）。下の手動インストールも引き続き代替として使えます。

### 代替：手動インストール（上級者・GPU向け）

自動セットアップの代わりに、前提ソフトを自分で入れることもできます。その場合、ランチャはシステムのPythonを使います。コマンドプロンプトで、上から順に入力します。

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

手動インストールとポータブルランタイムの両方がある場合は、ポータブル側が優先されます。手動側に戻したい場合は `backend/runtime/` を削除してください。

> Luaスクリプトは AviUtl 実機での動作検証が未実施です（公開仕様のパラメータコメント形式には準拠）。

## 使い方

### AviUtlから（スクリプト）

- タイムラインで StemSeparator オブジェクトを置き、ダイアログで入力MP3とプリセットを選び、「分離を実行する」にチェックを入れます。
- 一番最初の実行では、分離の代わりに自動セットアップの画面が開きます（上の「初回だけ自動セットアップ」参照）。終わったら、もう一度「分離を実行する」にチェックを入れてください。
- 分離そのものはLuaではなく外部プログラム（`backend/split.py`）が行います。バックグラウンドで起動するので AviUtl は固まりません。
- 完了後、生成された `.exo` をタイムラインへドラッグすると、ボーカルとそれ以外が別レイヤー・同じ位置に並びます。**Luaからはタイムラインへ直接オブジェクトを追加できないため、この手動ドラッグは必要です。**
- 前回の実行が途中で止まって「already running（実行中）」と出続ける場合は、`backend/stemseparator_running.lock` を手で消してください（通常は `split.py` が終了時に自動で消します）。

#### 「＋」メニュー版（アニメーション効果）

`StemSeparator.anm` は、同じランチャを **アニメーション効果** として使う版です。フィルタ効果の「＋」メニューから辿れます。

- 動画／画像／テキストオブジェクトの設定ダイアログで「＋」→「アニメーション効果」→ 一覧から「StemSeparator」を選ぶ。
- または単独で置く：タイムライン右クリック →「メディアオブジェクトの追加」→「フィルタ効果の追加」→「アニメーション効果」→「StemSeparator」。
- 効果の欄で曲のファイルを選び、「Preset」スライダで分け方を選び（0=2分割、1=4分割、2=カラオケ+ボーカル、3=ドラムだけ/残り）、「Run separation now」にチェックを入れます。始まったらチェックは外してください（入れたままだと、完了後に動画出力などで再実行されることがあります）。
- **なぜ曲のオブジェクト自体に付けられないの？** AviUtlの仕様で、音声ファイルオブジェクトの「＋」に出るのは内蔵の音声フィルタ（音量フェード／音声ディレイ／モノラル化）だけで、Luaスクリプトは一切付けられません。また、スクリプトからは「付けたオブジェクトのファイル名」も読めません（lua.txt の `obj.*` 変数に元ファイルの項目がありません）。そのため曲は効果側のファイル欄で選びます（音声オブジェクトと同じファイルを選んでください）。
- 付けたオブジェクトの映像は変わりません（裏で外部プログラムを起動するだけ）。進み具合の表示もないので、曲の隣に結果が出るのが完了の合図です。初回自動セットアップやロックファイルの扱いはカスタムオブジェクト版と同じです。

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
   - `AviUtl用メモ.txt` ＝ 各ファイルの役割を書いたメモ
   - 元の曲ファイルそのもの ＝ 元の名前のままのコピー（1曲分がこのフォルダに全部そろいます）

### 分け方を変える（設定）

アプリの「設定（トラック振り分け）」タブで、Demucsの4パート（ボーカル／ドラム／ベース／その他）をどの出力トラックに入れるか変更できます。同じトラックに入れたパートは混ざって1つのMP3になります。

| プリセット（AviUtlスクリプトでの番号） | 出力 |
|---|---|
| 0：ボーカル/それ以外（2分割）※デフォルト | vocals / それ以外 |
| 1：楽器ごと（4分割） | ボーカル／ドラム／ベース／その他 |
| 2：カラオケ+ボーカル | カラオケ（ボーカルなし）／ボーカル |
| 3：ドラムだけ/残り | ドラム／残り全部 |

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
- ポータブルランタイムもダウンロードには含まれません。自動セットアップが各PCの `backend/runtime/` に作ります（PCごとのフォルダなので、別のPCでは `setup.bat` を再実行してください）。
- このツール自体を公開サーバーに設置して不特定多数に使わせる運用はしないでください。友達と使う場合は、自宅LANやTailscaleのような閉じた範囲でどうぞ。

## ファイル構成

```
stem-separator-github/        （このリポジトリ。解凍すると StemSeparator/ が出ます）
  README.md                   このファイル（GitHubの説明欄）
  build-release.py            CPU版/GPU版のリリースZIPを dist/ に作る（配布者用）
  StemSeparator/
    StemSeparator.obj.lua     AviUtl用スクリプト入口（ランチャ）
    StemSeparator.anm         同じランチャのアニメーション効果版（「＋」メニュー版）
    setup.bat                 初回自動セットアップ（ダブルクリック。自動でも起動する）
    README.md                 このファイルと同じ内容
    unyo-memo.txt               運用方法のテキスト版（メモ帳用・日本語）
    OPERATION_MEMO_EN.txt     Operation notes (English, plain text for Notepad)
    settings.json             分け方の設定（参照用コピー）
    backend/
      app.py                  アプリ版本体＋処理本体
      split.py                コマンド版（GUIなし）。Luaからも起動される
      server.py               ブラウザ版本体
      settings.json           分け方の設定（正本）
      requirements.txt        pip用（demucs、手動インストール時用）
      setup-runtime.ps1       setup.bat から呼ばれる自動セットアップ本体
      VARIANT.txt             パッケージ種別（cpu / gpu。自動セットアップが参照）
      runtime/                自動セットアップが作るポータブルランタイム（配布には含まれない）
      start-app.bat           アプリ版の起動（ダブルクリック）
      start.bat               ブラウザ版の起動（ダブルクリック）
      build-exe.bat           exe化用（Windows上で実行、dist\StemSeparator.exe）
    guide/                    詳しいガイド（GUIDE.md・日本語）と画像
    inbox/                    ここに置いた曲もブラウザ版の一覧に出ます
    jobs/                     ブラウザ版の作業フォルダ
```

## ライセンス・クレジット

分離処理には Meta のオープンソースモデル [Demucs](https://github.com/facebookresearch/demucs) を使用しています。各ライブラリのライセンスはそれぞれに従います。
