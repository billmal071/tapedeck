# Installs or updates Tape Deck: irm https://tapedeck.godofshinobi.dev/install.ps1 | iex
# The code is at https://github.com/billmal071/x-video-saver

# In a block, so that it leaves nothing behind in the window it is pasted into. "exit" would close that window.
& {
    if ($ExecutionContext.SessionState.LanguageMode -ne 'FullLanguage') {
        Write-Host 'This computer does not let the installer run. That is common on a work computer: ask whoever looks after it. Nothing was changed.'
        $global:LASTEXITCODE = 1
        return
    }
    $ErrorActionPreference = 'Stop'
    $folder = "$env:USERPROFILE\Tape Deck for Chrome"
    $work = "$env:LOCALAPPDATA\tape-deck-" + [IO.Path]::GetRandomFileName().Substring(0, 8)
    $no_download = 'Could not download Tape Deck. Check your internet connection, then run this again. Nothing was changed.'
    $done = $made = $false

    Push-Location
    try {
        $manifest = "$folder\manifest.json"
        $there = Get-Item -LiteralPath $folder -Force -ErrorAction SilentlyContinue
        # A link leads to a folder that someone made for something else.
        if ($there -and ($there.LinkType -or -not ((Test-Path -LiteralPath $manifest) -and (Get-Content -Raw -LiteralPath $manifest) -match '"Tape Deck"'))) {
            throw 'Your user folder already has something else called Tape Deck for Chrome. Rename it, then run this again. Nothing was changed.'
        }
        $place = if ($there) { $folder } else { $env:USERPROFILE }
        try { [IO.File]::Create("$place\" + [IO.Path]::GetRandomFileName(), 1, 'DeleteOnClose').Dispose() }
        catch { throw "Tape Deck may not change $place. Nothing was changed." }

        [IO.Directory]::CreateDirectory($work) | Out-Null
        # Windows' own curl and tar can trip over names in other alphabets, so give them none.
        Set-Location -LiteralPath $work
        & curl.exe -fsSL --proto '=https' --retry 2 --connect-timeout 20 -o tape-deck.tar.gz https://tapedeck.godofshinobi.dev/tape-deck.tar.gz
        if ($LASTEXITCODE) { throw $no_download }
        & "$env:SystemRoot\System32\tar.exe" -xzf tape-deck.tar.gz
        if ($LASTEXITCODE) { throw $no_download }

        # Windows does not run script files unless told to, and this tells it for this one only.
        & "$env:SystemRoot\System32\WindowsPowerShell\v1.0\powershell.exe" -NoProfile -ExecutionPolicy Bypass -File "$work\helper\install.ps1" $folder
        if ($LASTEXITCODE) { return }  # it has said why

        # Last, so that a failed update leaves the extension and the helper matching. Over the old one, so that
        # nothing else someone keeps in that folder is lost.
        try {
            # This fails if something has appeared there since we looked. Then it is not ours to remove.
            if (-not $there) { New-Item -ItemType Directory -Path $folder | Out-Null; $made = $true }
            Get-ChildItem -LiteralPath "$work\extension" -Force | Copy-Item -Destination $folder -Recurse -Force
        } catch {
            throw "The helper is ready, but the extension could not be copied to $folder. $($_.Exception.Message) Once that is solved, run this again. If something has that folder open, close it first."
        }
        $done = $true
    } catch {
        Write-Host $_.Exception.Message -ForegroundColor Red
    } finally {
        Pop-Location
        Remove-Item -LiteralPath $work -Recurse -Force -ErrorAction SilentlyContinue
        # Half of a new folder would look like someone else's the next time.
        if ($made -and -not $done) { Remove-Item -LiteralPath $folder -Recurse -Force -ErrorAction SilentlyContinue }
        $global:LASTEXITCODE = [int](-not $done)
    }
    # Not from the temporary folder: Windows would then keep that folder for as long as Explorer is open.
    if ($done) { Start-Process explorer.exe -ArgumentList "/select,`"$folder`"" -WorkingDirectory $env:USERPROFILE }
}
