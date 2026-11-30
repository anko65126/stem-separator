# =====================================================================
# StemSeparator - first-run auto setup (portable runtime installer)
#
# Downloads everything the separator needs INTO this folder, so the
# tool afterwards runs entirely from the folder:
#
#   runtime\python\   Portable Python 3.12.8 (embeddable package)
#                     + pip + Demucs + PyTorch, all inside it.
#                     Which PyTorch build (CPU or GPU/CUDA) is
#                     installed follows the package variant in
#                     backend\VARIANT.txt ("cpu" or "gpu");
#                     override with: setup-runtime.ps1 -TorchFlavor gpu
#   runtime\ffmpeg\   ffmpeg.exe / ffprobe.exe (static build)
#   runtime\SETUP_DONE.txt   written ONLY when every step succeeded
#   runtime\setup.log        log of the last setup run
#
# - No administrator rights. No system-wide installs.
# - Safe to re-run: components that are already present are skipped.
# - If a component fails, its partial files are removed, so the next
#   run retries that component from scratch. SETUP_DONE.txt is never
#   written for a partial setup.
# - Requires an internet connection (first run only).
#   Rough download size: Python ~11 MB, ffmpeg ~115 MB,
#   PyTorch (CPU) + Demucs and their dependencies ~300-400 MB.
#   The GPU package installs the CUDA build of PyTorch instead:
#   several GB, and it needs an NVIDIA GPU (checked with
#   nvidia-smi before anything is downloaded).
#   The Demucs model itself (~80 MB) downloads separately on the
#   first separation run.
#
# This file is saved as UTF-8 with BOM so that Windows PowerShell 5.1
# reads the Japanese messages at the end correctly.
# =====================================================================

param(
    [ValidateSet('cpu', 'gpu')]
    [string]$TorchFlavor = ''
)

$ErrorActionPreference = 'Stop'
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
$ProgressPreference = 'SilentlyContinue'

$PythonVersion = '3.12.8'
$PythonZipUrl  = 'https://www.python.org/ftp/python/3.12.8/python-3.12.8-embed-amd64.zip'
$GetPipUrl     = 'https://bootstrap.pypa.io/get-pip.py'
$FfmpegZipUrl  = 'https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip'
$TorchIndexCpu = 'https://download.pytorch.org/whl/cpu'
$TorchIndexGpu = 'https://download.pytorch.org/whl/cu124'

$BackendDir  = $PSScriptRoot
$RuntimeDir  = Join-Path $BackendDir 'runtime'
$PythonDir   = Join-Path $RuntimeDir 'python'
$FfmpegDir   = Join-Path $RuntimeDir 'ffmpeg'
$DownloadDir = Join-Path $RuntimeDir '_download'
$MarkerFile  = Join-Path $RuntimeDir 'SETUP_DONE.txt'
$LogFile     = Join-Path $RuntimeDir 'setup.log'
$LockFile    = Join-Path $BackendDir 'stemseparator_running.lock'
$PythonExe   = Join-Path $PythonDir 'python.exe'
$SitePkgs    = Join-Path $PythonDir 'Lib\site-packages'
$VariantFile = Join-Path $BackendDir 'VARIANT.txt'
$FlavorState = Join-Path $RuntimeDir 'torch-flavor.txt'

function Log([string]$Message) {
    $line = '[{0}] {1}' -f (Get-Date -Format 'yyyy-MM-dd HH:mm:ss'), $Message
    Write-Host $line
    Add-Content -Path $LogFile -Value $line -Encoding UTF8
}

function Download([string]$Url, [string]$OutFile) {
    Log "Downloading: $Url"
    Invoke-WebRequest -Uri $Url -OutFile $OutFile -UseBasicParsing
    if (-not (Test-Path $OutFile)) {
        throw "Download produced no file: $Url"
    }
    $mb = [math]::Round((Get-Item $OutFile).Length / 1MB, 1)
    Log "Downloaded $mb MB -> $OutFile"
}

# ---------------------------------------------------------------------
# Package variant: which PyTorch build to install (cpu / gpu)
# -TorchFlavor wins; otherwise backend\VARIANT.txt decides;
# anything else (or a missing file) falls back to "cpu".
# ---------------------------------------------------------------------
if (-not $TorchFlavor) {
    if (Test-Path $VariantFile) {
        $TorchFlavor = (Get-Content $VariantFile -Raw).Trim().ToLower()
    }
}
if ($TorchFlavor -ne 'gpu') { $TorchFlavor = 'cpu' }
if ($TorchFlavor -eq 'gpu') {
    $TorchIndexUrl  = $TorchIndexGpu
    $TorchBuildName = 'GPU (CUDA 12.4) build'
} else {
    $TorchIndexUrl  = $TorchIndexCpu
    $TorchBuildName = 'CPU build'
}

function Get-InstalledFlavor {
    if (Test-Path $FlavorState) {
        return (Get-Content $FlavorState -Raw).Trim().ToLower()
    }
    return ''
}

function Test-NvidiaGpu {
    $smi = Get-Command 'nvidia-smi' -ErrorAction SilentlyContinue
    if (-not $smi) { return $false }
    & nvidia-smi -L 2>$null | Out-Null
    return ($LASTEXITCODE -eq 0)
}

# ---------------------------------------------------------------------
# Component: portable Python (embeddable package)
# ---------------------------------------------------------------------
function Test-PythonReady {
    return (Test-Path $PythonExe)
}

function Install-Python {
    if (Test-PythonReady) {
        Log 'Python: already present, skipping.'
        return
    }
    Log "Installing portable Python $PythonVersion ..."
    try {
        $zip = Join-Path $DownloadDir 'python-embed.zip'
        Download $PythonZipUrl $zip
        Expand-Archive -Path $zip -DestinationPath $PythonDir -Force

        # The embeddable package ships with "import site" commented
        # out in python312._pth; site-packages (where pip installs
        # Demucs) is only used when it is enabled.
        $pth = Get-ChildItem -Path $PythonDir -Filter 'python*._pth' |
            Select-Object -First 1
        if (-not $pth) {
            throw 'python*._pth not found in the embeddable package.'
        }
        $lines = Get-Content $pth.FullName
        $lines = $lines -replace '^\s*#\s*import site\s*$', 'import site'
        Set-Content -Path $pth.FullName -Value $lines -Encoding ASCII

        if (-not (Test-PythonReady)) {
            throw 'python.exe missing after extraction.'
        }
        Log 'Python: installed.'
    }
    catch {
        Log "Python install failed: $($_.Exception.Message)"
        Remove-Item $PythonDir -Recurse -Force -ErrorAction SilentlyContinue
        throw
    }
}

# ---------------------------------------------------------------------
# Component: pip (bootstrapped with get-pip.py)
# ---------------------------------------------------------------------
function Test-PipReady {
    return (Test-Path (Join-Path $PythonDir 'Scripts\pip.exe'))
}

function Install-Pip {
    if (Test-PipReady) {
        Log 'pip: already present, skipping.'
        return
    }
    Log 'Installing pip ...'
    try {
        $getpip = Join-Path $DownloadDir 'get-pip.py'
        Download $GetPipUrl $getpip
        & $PythonExe $getpip --no-warn-script-location
        if ($LASTEXITCODE -ne 0) {
            throw "get-pip.py exited with code $LASTEXITCODE."
        }
        if (-not (Test-PipReady)) {
            throw 'pip.exe missing after get-pip.py.'
        }
        Log 'pip: installed.'
    }
    catch {
        Log "pip install failed: $($_.Exception.Message)"
        Get-ChildItem -Path $SitePkgs -Filter 'pip*' -ErrorAction SilentlyContinue |
            Remove-Item -Recurse -Force -ErrorAction SilentlyContinue
        Get-ChildItem -Path (Join-Path $PythonDir 'Scripts') -Filter 'pip*' -ErrorAction SilentlyContinue |
            Remove-Item -Force -ErrorAction SilentlyContinue
        throw
    }
}

# ---------------------------------------------------------------------
# Component: Demucs + PyTorch (CPU or GPU build, per variant)
# ---------------------------------------------------------------------
function Test-DemucsReady {
    return (Test-Path (Join-Path $SitePkgs 'demucs')) -and
           (Test-Path (Join-Path $SitePkgs 'torch'))
}

function Install-Demucs {
    $installedFlavor = Get-InstalledFlavor
    if ((Test-DemucsReady) -and ($installedFlavor -eq $TorchFlavor)) {
        Log "Demucs + PyTorch ($TorchFlavor): already present, skipping."
        return
    }
    try {
        if (Test-DemucsReady) {
            Log "PyTorch flavor change detected ('$installedFlavor' -> '$TorchFlavor'). Reinstalling PyTorch ..."
            & $PythonExe -m pip install --no-warn-script-location --force-reinstall --no-deps torch torchaudio --index-url $TorchIndexUrl
        } else {
            Log "Installing PyTorch ($TorchBuildName). This is the biggest download - please wait ..."
            & $PythonExe -m pip install --no-warn-script-location torch torchaudio --index-url $TorchIndexUrl
        }
        if ($LASTEXITCODE -ne 0) {
            throw "pip install torch exited with code $LASTEXITCODE."
        }
        Log 'Installing Demucs ...'
        # numpy is named explicitly: demucs imports it at runtime
        # (demucs.transformer) but its pip metadata does not pull it
        # in, which otherwise surfaces as ModuleNotFoundError only
        # when the first separation runs.
        & $PythonExe -m pip install --no-warn-script-location demucs numpy
        if ($LASTEXITCODE -ne 0) {
            throw "pip install demucs exited with code $LASTEXITCODE."
        }
        if (-not (Test-DemucsReady)) {
            throw 'demucs / torch not found in site-packages after install.'
        }
        Set-Content -Path $FlavorState -Value $TorchFlavor -Encoding ASCII
        Log "Demucs + PyTorch ($TorchFlavor): installed."
    }
    catch {
        Log "Demucs install failed: $($_.Exception.Message)"
        Remove-Item $FlavorState -Force -ErrorAction SilentlyContinue
        foreach ($pat in 'demucs*', 'torch*', 'torchaudio*') {
            Get-ChildItem -Path $SitePkgs -Filter $pat -ErrorAction SilentlyContinue |
                Remove-Item -Recurse -Force -ErrorAction SilentlyContinue
        }
        throw
    }
}

# ---------------------------------------------------------------------
# Component: ffmpeg (static build from gyan.dev)
# ---------------------------------------------------------------------
function Test-FfmpegReady {
    return (Test-Path (Join-Path $FfmpegDir 'ffmpeg.exe'))
}

function Install-Ffmpeg {
    if (Test-FfmpegReady) {
        Log 'ffmpeg: already present, skipping.'
        return
    }
    Log 'Installing ffmpeg ...'
    $tmp = Join-Path $RuntimeDir '_ffmpeg_tmp'
    try {
        $zip = Join-Path $DownloadDir 'ffmpeg.zip'
        Download $FfmpegZipUrl $zip
        Expand-Archive -Path $zip -DestinationPath $tmp -Force
        $ff = Get-ChildItem -Path $tmp -Recurse -Filter 'ffmpeg.exe' |
            Select-Object -First 1
        if (-not $ff) {
            throw 'ffmpeg.exe not found in the downloaded archive.'
        }
        New-Item -ItemType Directory -Force -Path $FfmpegDir | Out-Null
        Copy-Item $ff.FullName (Join-Path $FfmpegDir 'ffmpeg.exe') -Force
        $fp = Get-ChildItem -Path $tmp -Recurse -Filter 'ffprobe.exe' |
            Select-Object -First 1
        if ($fp) {
            Copy-Item $fp.FullName (Join-Path $FfmpegDir 'ffprobe.exe') -Force
        }
        Log 'ffmpeg: installed.'
    }
    catch {
        Log "ffmpeg install failed: $($_.Exception.Message)"
        Remove-Item $FfmpegDir -Recurse -Force -ErrorAction SilentlyContinue
        throw
    }
    finally {
        Remove-Item $tmp -Recurse -Force -ErrorAction SilentlyContinue
    }
}

# ---------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------
$exitCode = 0
try {
    New-Item -ItemType Directory -Force -Path $RuntimeDir | Out-Null
    New-Item -ItemType Directory -Force -Path $DownloadDir | Out-Null
    Log '=== StemSeparator first-run setup started ==='
    Log "Runtime folder: $RuntimeDir"
    Log "Package variant (PyTorch flavor): $TorchFlavor"
    if ($TorchFlavor -eq 'gpu' -and -not (Test-NvidiaGpu)) {
        Write-Host ''
        Write-Host 'GPU package: no NVIDIA GPU was found (nvidia-smi).'
        Write-Host 'Please download the CPU package (StemSeparator-CPU) and use that instead.'
        Write-Host 'GPU版パッケージですが、NVIDIA製GPUが見つかりませんでした。'
        Write-Host 'CPU版（StemSeparator-CPU）をダウンロードして使ってください。'
        throw 'GPU package selected but no NVIDIA GPU found. Use the CPU package (StemSeparator-CPU) instead. / GPU版ですがNVIDIA製GPUが見つかりません。CPU版（StemSeparator-CPU）を使ってください。'
    }

    Install-Python
    Install-Pip
    Install-Demucs
    Install-Ffmpeg

    Log 'Verifying the installed runtime ...'
    & $PythonExe -c "import demucs.api, torch, numpy"
    if ($LASTEXITCODE -ne 0) {
        throw 'Verification failed: the portable Python cannot import demucs/torch.'
    }
    if ($TorchFlavor -eq 'gpu') {
        $cuda = (& $PythonExe -c "import torch; print(torch.cuda.is_available())") -join ''
        if ($cuda -ne 'True') {
            throw 'PyTorch is installed but CUDA is not available. Update the NVIDIA driver, or use the CPU package (StemSeparator-CPU).'
        }
        Log 'GPU check: CUDA is available.'
    }
    & (Join-Path $FfmpegDir 'ffmpeg.exe') -version | Select-Object -First 1 |
        ForEach-Object { Log "ffmpeg check: $_" }
    if ($LASTEXITCODE -ne 0) {
        throw 'Verification failed: ffmpeg.exe does not run.'
    }

    $pyVer = (& $PythonExe --version 2>&1) -join ' '
    $torchVer = (& $PythonExe -c "import torch; print(torch.__version__)") -join ''
    $demucsVer = (& $PythonExe -c "import demucs; print(demucs.__version__)") -join ''
    $marker = @(
        'StemSeparator portable runtime - setup completed'
        ('Date: {0}' -f (Get-Date -Format 'yyyy-MM-dd HH:mm:ss'))
        "Python: $pyVer (portable, python.org embeddable)"
        "PyTorch: $torchVer ($TorchBuildName)"
        "PyTorch flavor: $TorchFlavor"
        "Demucs: $demucsVer"
        'ffmpeg: gyan.dev release essentials build (runtime\ffmpeg)'
    )
    Set-Content -Path $MarkerFile -Value $marker -Encoding UTF8

    Log '=== Setup completed successfully ==='
    Write-Host ''
    Write-Host 'セットアップが完了しました。このフォルダだけで動作します。'
    Write-Host 'AviUtl から、または backend\start-app.bat から起動してください。'
    Write-Host '（初回の分離実行時に、Demucs のモデルが自動でダウンロードされます）'
}
catch {
    $exitCode = 1
    Log "=== Setup FAILED: $($_.Exception.Message) ==="
    Write-Host ''
    Write-Host 'Setup FAILED. Details: backend\runtime\setup.log'
    Write-Host 'Check your internet connection and run setup.bat again;'
    Write-Host 'finished components are skipped on the next run.'
    Write-Host 'セットアップに失敗しました。ネット接続を確認して、'
    Write-Host 'もう一度 setup.bat を実行してください（済んだ分は飛ばされます）。'
}
finally {
    Remove-Item $DownloadDir -Recurse -Force -ErrorAction SilentlyContinue
    # If the AviUtl Lua launcher started this setup, it left a lock
    # file behind; split.py is not running, so remove it here.
    Remove-Item $LockFile -Force -ErrorAction SilentlyContinue
}
exit $exitCode
