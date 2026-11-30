# =====================================================================
# StemSeparator - first-run auto setup (portable runtime installer)
#
# Downloads everything the separator needs INTO this folder, so the
# tool afterwards runs entirely from the folder:
#
#   runtime\python\   Portable Python 3.12.8 (embeddable package)
#                     + pip + Demucs + CPU PyTorch, all inside it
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
#   The Demucs model itself (~80 MB) downloads separately on the
#   first separation run.
#
# This file is saved as UTF-8 with BOM so that Windows PowerShell 5.1
# reads the Japanese messages at the end correctly.
# =====================================================================

$ErrorActionPreference = 'Stop'
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
$ProgressPreference = 'SilentlyContinue'

$PythonVersion = '3.12.8'
$PythonZipUrl  = 'https://www.python.org/ftp/python/3.12.8/python-3.12.8-embed-amd64.zip'
$GetPipUrl     = 'https://bootstrap.pypa.io/get-pip.py'
$FfmpegZipUrl  = 'https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip'
$TorchIndexUrl = 'https://download.pytorch.org/whl/cpu'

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
# Component: Demucs + CPU PyTorch
# ---------------------------------------------------------------------
function Test-DemucsReady {
    return (Test-Path (Join-Path $SitePkgs 'demucs')) -and
           (Test-Path (Join-Path $SitePkgs 'torch'))
}

function Install-Demucs {
    if (Test-DemucsReady) {
        Log 'Demucs + PyTorch: already present, skipping.'
        return
    }
    try {
        Log 'Installing PyTorch (CPU build). This is the biggest download - please wait ...'
        & $PythonExe -m pip install --no-warn-script-location torch torchaudio --index-url $TorchIndexUrl
        if ($LASTEXITCODE -ne 0) {
            throw "pip install torch exited with code $LASTEXITCODE."
        }
        Log 'Installing Demucs ...'
        & $PythonExe -m pip install --no-warn-script-location demucs
        if ($LASTEXITCODE -ne 0) {
            throw "pip install demucs exited with code $LASTEXITCODE."
        }
        if (-not (Test-DemucsReady)) {
            throw 'demucs / torch not found in site-packages after install.'
        }
        Log 'Demucs + PyTorch: installed.'
    }
    catch {
        Log "Demucs install failed: $($_.Exception.Message)"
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

    Install-Python
    Install-Pip
    Install-Demucs
    Install-Ffmpeg

    Log 'Verifying the installed runtime ...'
    & $PythonExe -c "import demucs, torch"
    if ($LASTEXITCODE -ne 0) {
        throw 'Verification failed: the portable Python cannot import demucs/torch.'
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
        "PyTorch: $torchVer (CPU build)"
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
