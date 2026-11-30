#!/usr/bin/env python3
"""Build the two release packages of StemSeparator: CPU and GPU.

Usage:
    python build-release.py

Output (in dist/, which is git-ignored - releases are built on demand):
    dist/StemSeparator-CPU/            folder copy (same layout as the ZIP)
    dist/StemSeparator-GPU/            folder copy
    dist/StemSeparator-CPU.zip
    dist/StemSeparator-GPU.zip

Each ZIP unzips to a single top folder named after the package:

    StemSeparator-CPU/
        README-variant.txt   which package this is + how to install
        StemSeparator/       the actual package - drop THIS folder
            ...              into AviUtl's script folder

The two packages are identical except for backend/VARIANT.txt
("cpu" or "gpu"), which tells the first-run auto setup
(backend/setup-runtime.ps1) which PyTorch build to install:
CPU build (light, works anywhere) or CUDA build (fast, needs an
NVIDIA GPU). Features and output quality are exactly the same.

Excluded from the packages: .git, dist/ itself, the per-machine
portable runtime (backend/runtime/), the launcher lock file,
__pycache__, and the contents of inbox/ and jobs/ (their .gitkeep
placeholders are kept).
"""

import shutil
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SRC = ROOT / "StemSeparator"
DIST = ROOT / "dist"

VARIANTS = {
    "cpu": {
        "package": "StemSeparator-CPU",
        "title_en": "CPU package - works on any Windows PC",
        "title_ja": "CPU package - dono Windows PC demo ugokimasu",
        "lines_en": [
            "This is the CPU package of StemSeparator.",
            "The first-run auto setup installs the CPU build of PyTorch:",
            "light (several hundred MB in total) and works on any PC,",
            "but separation is slow (tens of minutes per song).",
            "If you have an NVIDIA GPU and want speed, download the",
            "GPU package (StemSeparator-GPU) instead.",
        ],
        "lines_ja": [],
    },
    "gpu": {
        "package": "StemSeparator-GPU",
        "title_en": "GPU package - NVIDIA GPU required, fast separation",
        "title_ja": "GPU package - NVIDIA-sei GPU hissu, bunri ga kosoku desu",
        "lines_en": [
            "This is the GPU package of StemSeparator.",
            "An NVIDIA GPU is REQUIRED. The first-run auto setup checks",
            "for one (nvidia-smi) and stops with an explanation if none",
            "is found - in that case, download the CPU package",
            "(StemSeparator-CPU) instead.",
            "The auto setup installs the CUDA build of PyTorch:",
            "several GB to download, but separation takes only a few",
            "minutes per song.",
        ],
        "lines_ja": [],
    },
}

JA_LINES = {
    "cpu": [
        "これは StemSeparator の CPU版パッケージです。",
        "初回の自動セットアップでは CPU版の PyTorch が入ります。",
        "合計で数百MBと軽く、どのPCでも動きますが、分離は遅めです",
        "（1曲あたり数十分〜）。NVIDIA製GPUがあって速くしたい場合は、",
        "GPU版（StemSeparator-GPU）をダウンロードしてください。",
    ],
    "gpu": [
        "これは StemSeparator の GPU版パッケージです。",
        "NVIDIA製GPUが必須です。初回の自動セットアップで GPU の",
        "有無を確認し（nvidia-smi）、無い場合は説明を表示して",
        "止まります。その場合は CPU版（StemSeparator-CPU）を",
        "ダウンロードしてください。",
        "自動セットアップでは CUDA版の PyTorch が入ります。",
        "ダウンロードは数GBありますが、分離は1曲あたり数分程度です。",
    ],
}

JA_TITLES = {
    "cpu": "CPU版パッケージ ― どのWindows PCでも動きます",
    "gpu": "GPU版パッケージ ― NVIDIA製GPU必須・分離が高速です",
}

INSTALL_EN = [
    "",
    "[How to install]",
    "1. Unzip this ZIP (already done if you are reading this inside",
    "   the extracted folder).",
    "2. Put the inner \"StemSeparator\" folder, as-is, into AviUtl's",
    "   script folder (the \"script\" folder next to aviutl.exe).",
    "3. Restart AviUtl. If \"StemSeparator\" appears in the",
    "   custom-object list (and in the animation-effect list),",
    "   installation is complete.",
    "4. The first time you run a separation, the auto setup runs",
    "   once (internet required). See README.md inside the",
    "   StemSeparator folder for details.",
]

INSTALL_JA = [
    "",
    "【導入方法】",
    "1. このZIPを解凍する（解凍後のフォルダで読んでいる場合は済）。",
    "2. 中にある「StemSeparator」フォルダを、そのまま AviUtl の",
    "   script フォルダ（aviutl.exe と同じ階層）へ入れる。",
    "3. AviUtlを再起動する。カスタムオブジェクトの一覧に",
    "   「StemSeparator」が出てくれば導入完了。",
    "   （アニメーション効果の一覧にも同名で出ます。）",
    "4. 初めて分離を実行するとき、自動セットアップが1回だけ",
    "   走る（ネット接続が必要）。詳しくは StemSeparator フォルダ内の",
    "   README.md を見てください。",
]


def ignore_func(src_dir, names):
    """copytree ignore: runtime, caches, lock files, inbox/jobs contents."""
    ignored = []
    src_path = Path(src_dir)
    for name in names:
        p = src_path / name
        if name in ("__pycache__", "runtime", "stemseparator_running.lock"):
            ignored.append(name)
        elif name.endswith((".pyc", ".pyo")):
            ignored.append(name)
        elif p.is_dir() and name in ("inbox", "jobs"):
            # Keep the folder itself; its contents are filtered when
            # copytree recurses into it (only .gitkeep survives there).
            pass
        elif src_path.name in ("inbox", "jobs") and name != ".gitkeep":
            ignored.append(name)
    return ignored


def variant_note(flavor):
    v = VARIANTS[flavor]
    lines = [
        "StemSeparator - " + v["title_en"],
        "StemSeparator - " + JA_TITLES[flavor],
        "=" * 60,
        "",
        *v["lines_en"],
        "",
        *JA_LINES[flavor],
        *INSTALL_EN,
        *INSTALL_JA,
        "",
    ]
    return "\n".join(lines)


def build(flavor):
    v = VARIANTS[flavor]
    pkg_dir = DIST / v["package"]
    inner = pkg_dir / "StemSeparator"
    if pkg_dir.exists():
        shutil.rmtree(pkg_dir)
    shutil.copytree(SRC, inner, ignore=ignore_func)
    # The one functional difference between the packages:
    (inner / "backend" / "VARIANT.txt").write_text(flavor + "\n", encoding="ascii")
    (pkg_dir / "README-variant.txt").write_text(
        variant_note(flavor), encoding="utf-8-sig", newline="\n"
    )

    zip_path = DIST / (v["package"] + ".zip")
    if zip_path.exists():
        zip_path.unlink()
    files = sorted(p for p in pkg_dir.rglob("*") if p.is_file())
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
        for f in files:
            arc = f.relative_to(DIST).as_posix()
            assert all(ord(c) < 128 for c in arc), "non-ASCII zip entry: " + arc
            zf.write(f, arc)
    return pkg_dir, zip_path, len(files)


def main():
    if not SRC.is_dir():
        print("source folder not found: " + str(SRC), file=sys.stderr)
        return 1
    DIST.mkdir(exist_ok=True)
    for flavor in ("cpu", "gpu"):
        pkg_dir, zip_path, n = build(flavor)
        variant = (pkg_dir / "StemSeparator" / "backend" / "VARIANT.txt").read_text(
            encoding="ascii"
        ).strip()
        size_mb = zip_path.stat().st_size / (1024 * 1024)
        print(
            "%s: %d files, %.2f MB, VARIANT.txt = %r -> %s"
            % (zip_path.name, n, size_mb, variant, pkg_dir)
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
