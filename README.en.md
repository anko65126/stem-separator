# StemSeparator — Stem Separator for AviUtl (Vocals / Accompaniment Split)

[日本語](README.md) | **English**

---

## Overview

Give it a song file (mp3, etc.) and it creates **two MP3s: vocals only, and everything else (the accompaniment)**.
It also writes an AviUtl layout file (.exo), so you can drag it onto the AviUtl timeline and the two tracks land on separate layers, aligned at the same start position.
The split is configurable per instrument (vocals / drums / bass / other) in the settings.
It ships as an **AviUtl script package**: drop the extracted folder into AviUtl's `script` folder and it appears in AviUtl's custom-object list.

![Workflow](StemSeparator/guide/images/02-flow-en.png)

> A detailed step-by-step guide (in Japanese) is in [StemSeparator/guide/GUIDE.md](StemSeparator/guide/GUIDE.md).
> Plain-text versions of these instructions are included in the `StemSeparator` folder: **unyo-memo.txt** (Japanese) and **OPERATION_MEMO_EN.txt** (English) — both open cleanly in Windows Notepad.

## Download

Downloads are on this repository's **Releases** page:
https://github.com/anko65126/stem-separator/releases

1. Open the Releases page and open **v1.0.0**.
2. In the **Assets** list (near the bottom of the release), click a file name to download it.
3. The files you need depend on the package (see "Which package to download" below for how to choose):
   - **CPU package:** download the single `StemSeparator-CPU-FULL.zip` and unzip it — done.
   - **GPU package:** the ZIP is split into two parts. Download **all three** files — `StemSeparator-GPU-FULL.zip.001`, `StemSeparator-GPU-FULL.zip.002` and `join-gpu-zip.bat` — into the **same folder**, then double-click `join-gpu-zip.bat`. A joined `StemSeparator-GPU-FULL.zip` appears; unzip that. (Manual join: `copy /b StemSeparator-GPU-FULL.zip.001+StemSeparator-GPU-FULL.zip.002 StemSeparator-GPU-FULL.zip`)
4. Once unzipped, install as described below: put the `StemSeparator` folder into AviUtl's script folder.

## Features

- Default 2-split: `vocals.mp3` + `no_vocals.mp3`, generated from the same source with matched length
- Generates an AviUtl `.exo` file so both tracks are placed on the timeline in one drag
- Per-instrument grouping in settings: presets for 2-split, 4-split (one file per instrument), karaoke + vocals, and drums-only / the rest; custom groupings are saved to `backend/settings.json`
- Also outputs WAV versions (48 kHz PCM) for frame-exact alignment when MP3 encoder delay matters
- AviUtl Lua launcher script, a Windows desktop app, a browser UI version, and a command-line version — all driving the same separation core
- Everything runs locally on your own PC — your audio files are never uploaded anywhere

## Which package to download: CPU or GPU

This tool is distributed as **two all-in-one packages**. They are the
same tool with the same features and the same output quality — the
only difference is the PyTorch build bundled inside, that is,
**speed and required hardware**:

| Package | For | Separation speed |
|---|---|---|
| **StemSeparator-CPU** | Any Windows PC | Slow (tens of minutes per song) |
| **StemSeparator-GPU** | PCs with an **NVIDIA GPU** | Fast (a few minutes per song) |

- No NVIDIA GPU -> download the **CPU** package.
- Not sure -> the CPU package always works.

## Installation (AviUtl script folder)

Installation is four steps.

1. Download the package for your PC, following the Download section above.
2. Unzip it. You get a folder named `StemSeparator-CPU` (or `StemSeparator-GPU`); inside it is a folder named `StemSeparator`.
3. Put that inner `StemSeparator` folder, as-is, into **AviUtl's script folder** (the `script` folder next to `aviutl.exe`).
4. Restart AviUtl. If "StemSeparator" appears in the custom-object list, installation is complete. (It also appears in the animation-effect list — that is the "+" menu version, `StemSeparator.anm`.)

### No setup needed (everything is in the ZIP)

The release ZIPs are **all-in-one**. The portable runtime (Python,
Demucs + PyTorch, ffmpeg) and the separation model are already inside
`backend/runtime/` when you unzip — there is nothing to install and
nothing to download on first run. Just unzip, drop the folder into
AviUtl's script folder, and use it. It also works offline.

(Only if you received the plain source package without a bundled
runtime: the first run then starts an automatic setup that downloads
the runtime into the folder. `setup.bat` in the `StemSeparator`
folder runs it manually; a manual install is outlined in
OPERATION_MEMO_EN.txt.)

> The Lua script has NOT been verified on a real AviUtl installation yet (it follows the published AviUtl script parameter format).

## Usage

### From AviUtl (script)

- Place a StemSeparator object on the timeline, choose the input MP3 and a preset in its dialog, and tick "Run separation now".
- The separation itself is NOT done in Lua; the external program (`backend/split.py`) does it, launched in the background so AviUtl does not freeze.
- When it finishes, drag the generated `.exo` onto the timeline: vocals and accompaniment appear on separate layers, aligned. **Lua cannot add objects to the timeline directly, so this manual drag is required.**
- If a previous run was interrupted and "already running" is shown forever, delete `backend/stemseparator_running.lock` by hand. (Normally `split.py` deletes the lock itself when it exits.)

#### Plus-menu version (animation effect)

`StemSeparator.anm` is the same launcher as an **animation effect**, so it can be reached from the filter-effect "+" menu:

- On a video / image / text object: open its settings dialog, press "+", choose "Animation effect", then select "StemSeparator" in the effect's drop-down list.
- Or place it on its own: timeline right-click -> add media object -> add filter effect -> "Animation effect" -> "StemSeparator".
- In the effect's fields, choose the song file, pick a preset with the "Preset" slider (0 = two_split, 1 = four_split, 2 = karaoke_plus_vocals, 3 = drums_only_rest), and tick "Run separation now". Untick it once the job has started (if left ticked, a new job may start after the current one finishes, e.g. during a video export).
- **Why not on the song object itself?** AviUtl's specification does not allow it: an audio file object's "+" menu offers only the built-in audio filters (volume fade / audio delay / mono mixdown) — no Lua script of any kind can be attached to an audio object. A script also cannot read the file path of the object it is attached to (the `obj.*` variables in lua.txt have no source-file entry), which is why the song is chosen in the effect's own file field — pick the same file as your audio object.
- The effect never changes the host object's picture (it only launches the backend) and shows no progress display; the separated files appearing next to the song are the completion signal. The lock-file behaviour is the same as the custom-object version.

### Desktop app / browser / command line (same folder)

- Desktop app: double-click **`backend/start-app.bat`**.
- Browser version: double-click `backend/start.bat` — it opens http://127.0.0.1:8766/ .
- Command line: `python backend/split.py <input.mp3> --preset four_split`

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

1. Open your project in AviUtl.
2. Drag the generated **`<song name>_stems.exo`** onto the timeline.
3. Vocals and accompaniment appear on separate layers at the same start position (with a 3- or 4-split, that many layers appear).
4. Adjust each layer's volume to taste (make the vocal stand out, mute it for karaoke, etc.).

> MP3 can shift very slightly at the head due to encoder delay. If you need exact alignment, use the WAV versions that are output alongside.
> The .exo file follows the published AviUtl object-file format (INI) and is automatically tested, but it has not been verified on a real AviUtl installation. No native AviUtl plugin (.auf) is included.

## How long it takes

| Environment | Per song (3–5 min) |
|---|---|
| With GPU (e.g. RTX 4060) | A few minutes |
| CPU only | Tens of minutes or more |

## Notes

- Use this **only with your own audio, or audio you have permission to use, for private use**. It is not a tool for distributing or publishing other people's music.
- All processing happens on your own PC. Audio files are never sent to an external server.
- This GitHub repository holds the source only. The release ZIPs bundle the Demucs model and the portable runtime (`backend/runtime/`), so the ZIP version needs no downloads and keeps working even if you copy the folder to another PC.
- Please do not host this tool on a public server for unspecified users. To share it with friends, keep it inside a closed network such as your home LAN or Tailscale.

## What's inside the ZIP

Unzip the release ZIP and you get the following, from the top, one by one:

- `StemSeparator-CPU/` (or `StemSeparator-GPU/`) — the folder that comes out of the ZIP. Inside it:
  - `README-variant.txt` — a short note saying which package this is (CPU or GPU). Read it once; you don't need to touch it.
  - `StemSeparator/` — the folder you put into AviUtl's `script` folder, as-is. Its contents, from the top:
    - `StemSeparator.obj.lua` — the AviUtl launcher (custom-object version). Don't touch.
    - `StemSeparator.anm` — the "+" menu (animation effect) version of the launcher. Don't touch.
    - `setup.bat` — fallback auto setup, only for a source package without the bundled runtime. You normally never run it.
    - `README.md` / `README.en.md` — this document (Japanese / English).
    - `unyo-memo.txt` / `OPERATION_MEMO_EN.txt` — plain-text operation notes (Japanese / English) that open in Notepad.
    - `settings.json` — reference copy of the split settings. Normally changed from the app, not by hand.
    - `backend/` — the program itself. You only open this folder to double-click a start bat:
      - `start-app.bat` — starts the desktop app. This is the one you double-click.
      - `start.bat` — starts the browser version.
      - `app.py` / `split.py` / `server.py` — the program bodies (app / command line / browser). Don't touch.
      - `settings.json` — the real split settings (the app saves here).
      - `runtime/` — the bundled portable runtime and the separation model. Don't touch — deleting it breaks the tool.
      - `setup-runtime.ps1` / `VARIANT.txt` / `requirements.txt` / `build-exe.bat` — setup and build helpers. Don't touch.
    - `guide/` — the detailed step-by-step guide (in Japanese) and its images. Read-only reference.
    - `inbox/` — songs placed here also appear in the browser version's list. Optional.
    - `jobs/` — the browser version's working folder. Don't touch.

## Contact

This tool will be announced on Suihan-ja's X account. For bug reports or any other contact, please send a DM to Suihan-ja (ご飯戦隊 炊飯ジャー, @suihanzya12) on X:
https://x.com/suihanzya12

## Credits

Separation uses [Demucs](https://github.com/facebookresearch/demucs), Meta's open-source model. Each library is under its own license.
