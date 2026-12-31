# Fixed worker. Request data is ASCII JSON on stdin and is never executable.
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
try {
    $req = [Console]::ReadLine() | ConvertFrom-Json
    $root = [Environment]::GetFolderPath('Windows')
    $reg = [Microsoft.Win32.Registry]::LocalMachine
    $tokens = 'SOFTWARE\Microsoft\Speech\Voices\Tokens'
    $stage = 3
    $allowed = @{}
    foreach ($person in @('David','Zira')) {
        $id = "TTS_MS_EN-US_$($person.ToUpperInvariant())_11.0"
        $name = "Microsoft $person Desktop"
        $token = $reg.OpenSubKey("$tokens\$id")
        if (!$token) { continue }
        $stage = [Math]::Max($stage,6)
        $attrs = $token.OpenSubKey('Attributes')
        if (!$attrs -or $attrs.GetValue('Language') -ne '409' -or
            $attrs.GetValue('Vendor') -ne 'Microsoft') { continue }
        $stage = [Math]::Max($stage,7)
        $clsid = $token.GetValue('CLSID')
        if ($clsid -notmatch '^\{[0-9a-f-]{36}\}$') { continue }
        $server = [Microsoft.Win32.Registry]::ClassesRoot.OpenSubKey("CLSID\$clsid\InprocServer32")
        if (!$server) { continue }
        $dll = [Environment]::ExpandEnvironmentVariables([string]$server.GetValue(''))
        $engine = "$root\System32\Speech\Engines\TTS\MSTTSEngine.dll"
        if ($dll -ne $engine -or ![IO.File]::Exists($engine)) { continue }
        $stage = 8
        # VoicePath can identify a family of files rather than one file.
        # Only probe fixed Windows directories and the two exact Microsoft stems.
        $stem = if ($person -eq 'David') { 'M1033David' } else { 'F1033Zira' }
        $file = [Environment]::ExpandEnvironmentVariables([string]$token.GetValue('VoicePath'))
        $lang = [Environment]::ExpandEnvironmentVariables([string]$token.GetValue('LangDataPath'))
        foreach ($dir in @("$root\Speech\Engines\TTS\en-US", "$root\Speech_OneCore\Engines\TTS\en-US")) {
            if ($file -ne "$dir\$stem" -or $lang -ne "$dir\MSTTSLocEnUS.dat") { continue }
            if (![IO.File]::Exists($lang)) { continue }
            $files = [IO.Directory]::GetFiles($dir, "$stem*")
            if ($files.Length -gt 0) { $allowed[$name] = $id }
        }
    }
    if ($allowed.Count -eq 0) { exit $stage }
    Add-Type -AssemblyName System.Speech
    $synth = New-Object System.Speech.Synthesis.SpeechSynthesizer
    try {
        $synth.SetOutputToNull()
        $voices = @($synth.GetInstalledVoices() | Where-Object {
            $v = $_.VoiceInfo
            $_.Enabled -and $allowed.ContainsKey($v.Name) -and $v.Culture.Name -ceq 'en-US' -and
                ($v.Id -eq $allowed[$v.Name] -or $v.Id -eq "HKEY_LOCAL_MACHINE\$tokens\$($allowed[$v.Name])")
        })
        if ($req.op -ceq 'list') {
            foreach ($entry in $voices) { [Console]::WriteLine($entry.VoiceInfo.Name) }
        } else {
            $match = @($voices | Where-Object { $_.VoiceInfo.Name -ceq $req.voice })
            if ($req.op -cne 'wav' -or $match.Count -ne 1 -or $req.locale -cne 'en-US' -or
                $req.text -cnotmatch '^[A-Za-z0-9 .,!?-]{1,160}$') { exit 4 }
            $synth.SelectVoice($req.voice)
            if ($synth.Voice.Id -ne $match[0].VoiceInfo.Id -or $synth.Voice.Culture.Name -cne 'en-US') { exit 4 }
            $stream = [IO.MemoryStream]::new([byte[]]::new(2097152))
            $stream.SetLength(0)
            $synth.SetOutputToWaveStream($stream)
            $synth.Speak([string]$req.text)
            $synth.SetOutputToNull()
            $bytes = $stream.ToArray()
            [Console]::OpenStandardOutput().Write($bytes,0,$bytes.Length)
        }
    } finally { $synth.Dispose() }
} catch { exit 5 }
