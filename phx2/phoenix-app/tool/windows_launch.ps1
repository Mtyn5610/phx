$ErrorActionPreference = "Stop"
$dir = Resolve-Path "build/windows/x64/runner/Release"
if (Test-Path "$env:LOCALAPPDATA/Phoenix/mini.pmb") { throw "Expected clean runner" }
$timer = [Diagnostics.Stopwatch]::StartNew()
$app = Start-Process "$dir/phoenix_app.exe" -WorkingDirectory $dir -PassThru
try {
    do {
        Start-Sleep -Milliseconds 250
        $app.Refresh()
        if ($app.HasExited) { throw "Early exit" }
    } until ($app.MainWindowHandle -ne 0 -or $timer.ElapsedMilliseconds -gt 30000)
    if ($app.MainWindowHandle -eq 0) { throw "Missing window" }
    $first = $timer.ElapsedMilliseconds
    Start-Sleep -Seconds 3
    $app.Refresh()
    if ($app.HasExited -or !$app.Responding) { throw "Window unresponsive" }
    $runtime = $app.Modules | Where-Object ModuleName -Match '^(msvcp|vcruntime|ucrtbase)'
    $runtime | ForEach-Object { Write-Host $_.ModuleName }
    if ($runtime.ModuleName -match 'd\.dll$') { throw "Debug runtime loaded" }
    Write-Host "RELEASE first-window-ms=$first working-set=$($app.WorkingSet64)"
} finally {
    if (!$app.HasExited) { $app.Kill(); $app.WaitForExit() }
}
