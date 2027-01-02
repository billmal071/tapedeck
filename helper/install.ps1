# Sets up Tape Deck's helper. Everything it needs goes in its own folder, and Chrome is told where that is.
# Run it again to update: a new copy is made beside the old one, and Chrome moves to it once it works.
param([string] $folder)  # where the person will find the extension, when that is not beside this
$ErrorActionPreference = 'Stop'

# A Python that runs from any folder: https://github.com/astral-sh/python-build-standalone
$python_version = '3.13.18+20261215'
$app = "$env:LOCALAPPDATA\Tape Deck"
$run = "$app\run.bat"
$pip_settings = $env:PIP_CONFIG_FILE
$new = $null
$switched = $false
$finished = $false
$failed = ''
$no_download = 'Could not get what Tape Deck needs. Check your internet connection and free space, then run this again.'

function Get-Sha256([byte[]] $bytes) {
    -join ([Security.Cryptography.SHA256]::Create().ComputeHash($bytes) | ForEach-Object { $_.ToString('x2') })
}

function Get-Current {
    if (Test-Path -LiteralPath $run) { @(Get-Content -LiteralPath $run -TotalCount 2 -ErrorAction SilentlyContinue)[1] -replace '^rem runtime: ' } else { '' }
}

function Test-Program($program, $arguments) {
    try { & $program @arguments | Out-Null } catch { return $false }
    $LASTEXITCODE -eq 0
}

function Get-Python {
    Write-Host 'Downloading what Tape Deck needs (about 110 MB).'
    $tag = $python_version.Split('+')[1]
    & curl.exe -fL --progress-bar --proto '=https' --retry 2 --connect-timeout 20 -o python.tar.gz `
        "https://github.com/astral-sh/python-build-standalone/releases/download/$tag/cpython-$($python_version.Replace('+', '%2B'))-$build-install_only_stripped.tar.gz"
    if ($LASTEXITCODE) { throw $no_download }
    if ((Get-Sha256 ([IO.File]::ReadAllBytes("$runtime\python.tar.gz"))) -ne $sum) {
        throw 'The download was not the file it should be, so it was not used. Run this again.'
    }
    & "$env:SystemRoot\System32\tar.exe" -xzf python.tar.gz
    if ($LASTEXITCODE) { throw $no_download }
    Remove-Item -LiteralPath "$runtime\python.tar.gz"
}

function Install-Packages($arguments) {
    & $python -I -m pip install --isolated --quiet --disable-pip-version-check --no-input --no-cache-dir --no-warn-script-location --retries 2 --only-binary ':all:' @arguments | Out-Host
    if ($LASTEXITCODE) { throw $no_download }
}

function Add-Tools {
    Write-Host 'Getting the latest yt-dlp and ffmpeg. This can take a minute or two.'
    # Without internet pip keeps the version it has and calls that a success, so yt-dlp is always fetched again.
    Install-Packages @('--force-reinstall', '--no-deps', 'yt-dlp')
    [IO.Directory]::CreateDirectory("$runtime\bin") | Out-Null
    if ($env:PROCESSOR_ARCHITECTURE -eq 'ARM64') {  # Deno comes only for the other kind of processor, which Windows 11 can imitate
        Install-Packages @('--upgrade', 'yt-dlp[default,curl-cffi]', 'imageio-ffmpeg')
        Install-Packages @('--platform', 'win_amd64', '--no-deps', '--target', 'deno', 'deno')
        Move-Item -LiteralPath "$runtime\deno\bin\deno.exe" -Destination "$runtime\bin\deno.exe"
    } else {
        Install-Packages @('--upgrade', 'yt-dlp[default,curl-cffi,deno]', 'imageio-ffmpeg', 'deno')
    }
    [IO.File]::WriteAllText("$runtime\bin\yt-dlp.py", "import yt_dlp`r`nyt_dlp.main()`r`n")
    Get-ChildItem -LiteralPath "$runtime\python\Lib\site-packages\imageio_ffmpeg\binaries" -Filter 'ffmpeg*.exe' | Select-Object -First 1 |
        ForEach-Object { New-Item -ItemType HardLink -Path "$runtime\bin\ffmpeg.exe" -Value $_.FullName | Out-Null }
    if (-not ((Test-Program $python @('-I', "$runtime\bin\yt-dlp.py", '--version')) -and (Test-Program "$runtime\bin\ffmpeg.exe" @('-version')) -and
              (Test-Program $python @('-I', '-c', 'import pyexpat')))) {
        throw 'yt-dlp or ffmpeg does not run on this computer.'
    }
}

function Move-IntoPlace($from, $to) {  # whole, so Chrome never reads half a file
    for ($try = 1; $true; $try++) {
        try {
            if (Test-Path -LiteralPath $to) { [IO.File]::Replace($from, $to, "$from.old") } else { [IO.File]::Move($from, $to) }
            break
        } catch {
            # Windows can put the old file aside and then fail.
            if (-not (Test-Path -LiteralPath $to) -and (Test-Path -LiteralPath "$from.old")) { Move-Item -LiteralPath "$from.old" -Destination $to -ErrorAction SilentlyContinue }
            if ($try -eq 5) { throw }
            Start-Sleep -Seconds 1
        }
    }
    Remove-Item -LiteralPath "$from.old" -ErrorAction SilentlyContinue
}

Push-Location
try {
    if ($ExecutionContext.SessionState.LanguageMode -ne 'FullLanguage') {
        throw 'This computer does not let the installer run. That is common on a work computer: ask whoever looks after it.'
    }
    switch ($env:PROCESSOR_ARCHITECTURE) {
        'AMD64' { $build = 'x86_64-pc-windows-msvc'; $deno = 'python\Scripts\deno.exe'; $sum = '8eeb270d51cc9cd544cb6c314719f170b251859b61016ec7915494d016ef5932' }
        'ARM64' { $build = 'aarch64-pc-windows-msvc'; $deno = 'bin\deno.exe'; $sum = '5c4f730b340221d5513ca9f6490d85e987b7ea295287534bd03a5b4712e0b6db' }
        default { throw 'Tape Deck needs 64-bit Windows 10 or 11.' }
    }
    $downloads = (New-Object -ComObject Shell.Application).NameSpace('shell:Downloads').Self.Path
    if (Test-Path -LiteralPath "$downloads\Tape Deck" -PathType Leaf) {
        throw 'Downloads\Tape Deck is a file, so videos cannot be saved there. Rename it, then run this again.'
    }

    $current = Get-Current
    $new = "runtime-$python_version." + [IO.Path]::GetRandomFileName().Substring(0, 8)
    $runtime = "$app\$new"
    $python = "$runtime\python\python.exe"
    [IO.Directory]::CreateDirectory($runtime) | Out-Null
    # Windows' own curl and tar can trip over names in other alphabets, so give them none.
    Set-Location -LiteralPath $runtime

    $env:PIP_CONFIG_FILE = 'nul'
    $reused = $false
    if ($current -like "runtime-$python_version.*" -and $current -notmatch '[\\/]' -and (Test-Program "$app\$current\python\python.exe" @('-I', '-m', 'pip', '--version'))) {
        try {
            Copy-Item -LiteralPath "$app\$current\python" -Destination $runtime -Recurse
            Add-Tools
            $reused = $true
        } catch {
            Get-ChildItem -LiteralPath $runtime | Remove-Item -Recurse -Force
        }
    }
    if (-not $reused) {
        Get-Python
        Add-Tools
    }
    $check = 'import subprocess, sys; sys.stderr = None; sys.exit(subprocess.run(sys.argv[2:], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=float(sys.argv[1])).returncode != 0)'
    $seconds = if ($env:TAPEDECK_DENO_SECONDS) { $env:TAPEDECK_DENO_SECONDS } else { 30 }
    if (-not (Test-Program $python @('-I', '-c', $check, $seconds, "$runtime\$deno", '--version'))) { Write-Host 'Note: YouTube may not work on this computer. Everything else does.' }
    Copy-Item -LiteralPath "$PSScriptRoot\tapedeck.py" -Destination $runtime

    $key = [Convert]::FromBase64String((Get-Content -Raw -LiteralPath "$PSScriptRoot\..\extension\manifest.json" | ConvertFrom-Json).key)
    $extension = -join ((Get-Sha256 $key).Substring(0, 32).ToCharArray() | ForEach-Object { [char](97 + [Convert]::ToInt32("$_", 16)) })
    $registration = 'dev.godofshinobi.tapedeck.json'
    [IO.File]::WriteAllText("$runtime\$registration", ([ordered]@{
        name = 'dev.godofshinobi.tapedeck'; description = 'Tape Deck helper'; path = $run; type = 'stdio'; allowed_origins = @("chrome-extension://$extension/")
    } | ConvertTo-Json))
    # cmd reads a .bat as it goes: "& exit" stops it reading on in a newer one when the helper ends.
    [IO.File]::WriteAllText("$runtime\run.bat", (@(
        '@echo off'
        "rem runtime: $new"
        'cd /d "%~dp0"'
        "set ""PATH=%~dp0$new\bin;%SystemRoot%\System32;%SystemRoot%"""
        'set "TAPEDECK=%~dp0"'
        """%~dp0$new\python\python.exe"" -I ""%~dp0$new\tapedeck.py"" & exit"
        '') -join "`r`n"))

    try { Move-IntoPlace "$runtime\run.bat" $run } catch { throw 'Another program is using run.bat in the Tape Deck folder. Wait a minute, then run this again.' }
    $switched = $true
    Move-IntoPlace "$runtime\$registration" "$app\$registration"
    New-Item -Path 'HKCU:\Software\Google\Chrome\NativeMessagingHosts\dev.godofshinobi.tapedeck' -Value "$app\$registration" -Force | Out-Null

    try {
        $running = (Get-CimInstance Win32_Process | ForEach-Object { $_.CommandLine }) -join "`n"
        Get-ChildItem -LiteralPath $app -Directory -Filter 'runtime-*' |
            Where-Object { $_.Name -ne $new -and $_.LastWriteTime -lt (Get-Date).AddHours(-1) -and -not $running.Contains("\$($_.Name)\") } |
            Remove-Item -Recurse -Force -ErrorAction SilentlyContinue
    } catch { }

    Write-Host "Tape Deck's helper is ready. Next, in Chrome: open chrome://extensions and reload Tape Deck."
    Write-Host 'First time? Turn on Developer mode there, click Load unpacked and choose this folder:'
    Write-Host $(if ($folder) { $folder } else { [IO.Path]::GetFullPath("$PSScriptRoot\..\extension") })
    $finished = $true
} catch {
    $failed = $_.Exception.Message
} finally {
    $env:PIP_CONFIG_FILE = $pip_settings
    Pop-Location
    $switched = $switched -or ($new -and (Get-Current) -eq $new)
    if (-not $finished) {
        if (-not $failed) { $failed = 'Stopped.' }
        # Not the error stream: where PowerShell is limited, only Write-Host still works.
        Write-Host "$failed $(if ($switched) { 'Run this again to finish.' } else { 'Nothing was changed.' })"
    }
    if ($new -and -not $switched) {
        Remove-Item -LiteralPath "$app\$new" -Recurse -Force -ErrorAction SilentlyContinue
        if ((Test-Path -LiteralPath $app) -and -not (Get-ChildItem -LiteralPath $app -Force)) { Remove-Item -LiteralPath $app }
    }
}
if ($failed) { exit 1 }
