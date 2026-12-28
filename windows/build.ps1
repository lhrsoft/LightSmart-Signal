# PowerShell 7 or Windows PowerShell 5.1. Build in a fresh folder.
[CmdletBinding()]
param([string]$RuntimeArchive, [switch]$Install)
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
if ($PSVersionTable.PSVersion -lt [version]'5.1' -or -not [Environment]::Is64BitProcess -or
    [Environment]::OSVersion.Version.Major -lt 10 -or $env:PROCESSOR_ARCHITECTURE -ne 'AMD64') {
    throw 'Run 64-bit PowerShell on Windows 10/11 x64.'
}
$identity = [Security.Principal.WindowsIdentity]::GetCurrent()
if ($Install -and [Security.Principal.WindowsPrincipal]::new($identity).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    throw 'Install as your regular user. Do not elevate.'
}
$framework = Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319'
$csc = Join-Path $framework 'csc.exe'
if (-not (Test-Path -LiteralPath $csc -PathType Leaf) -or
    (Get-ItemPropertyValue -LiteralPath 'HKLM:\SOFTWARE\Microsoft\NET Framework Setup\NDP\v4\Full' -Name Release) -lt 528040) {
    throw 'Requires .NET Framework 4.8 or newer with the system C# compiler.'
}
$url = 'https://www.python.org/ftp/python/3.14.4/python-3.14.4-embed-amd64.zip'
$expected = 'cda80a9b1e75c0f1b4f9872ca1b417f0d19bce32facc811aea9180e70fad5fb9'
function Get-SignalDigest([string]$Path) {
    (Get-FileHash -LiteralPath $Path -Algorithm SHA256).Hash.ToLowerInvariant()
}
function Invoke-SignalProgram([string]$File, [string[]]$Arguments) {
    $result = Start-Process -FilePath $File -ArgumentList $Arguments -WindowStyle Hidden -PassThru -Wait
    if ($result.ExitCode -ne 0) { throw "Program failed with code $($result.ExitCode): $File" }
}
function Invoke-SignalCompile([string[]]$Options) {
    & $csc /nologo /optimize+ /platform:x64 /codepage:65001 @Options
    if ($LASTEXITCODE) { throw 'C# compilation failed.' }
}
if ($RuntimeArchive) { $RuntimeArchive = (Get-Item -LiteralPath $RuntimeArchive).FullName }
Add-Type -AssemblyName System.IO.Compression,System.IO.Compression.FileSystem
Push-Location -LiteralPath $PSScriptRoot
try {
    $out = 'build-' + [guid]::NewGuid().ToString('N')
    $work = (New-Item -ItemType Directory -Path $out).FullName
    $app = (New-Item -ItemType Directory -Path "$out\app").FullName
    $archive = Join-Path $work 'python.zip'
    if ($RuntimeArchive) {
        [IO.File]::Copy($RuntimeArchive, $archive, $false)
    } else {
        $tls = [Net.ServicePointManager]::SecurityProtocol
        try {
            [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
            Invoke-WebRequest -UseBasicParsing -Uri $url -MaximumRedirection 0 -OutFile $archive -TimeoutSec 120
        } finally { [Net.ServicePointManager]::SecurityProtocol = $tls }
    }
    if ((Get-SignalDigest $archive) -ne $expected) { throw 'Python archive SHA-256 mismatch.' }
    [IO.Compression.ZipFile]::ExtractToDirectory($archive,"$app\runtime")
    Invoke-SignalCompile @('/target:exe',"/out:$out\Artwork.exe",'/r:System.Drawing.dll','Artwork.cs')
    & "$work\Artwork.exe" $work
    if ($LASTEXITCODE) { throw 'Artwork generation failed.' }
    Invoke-SignalCompile @('/target:winexe',"/win32icon:$out\LightSmart.ico",'/win32manifest:app.manifest',
        "/out:$out\app\LightSmart.Signal.exe","/resource:$out\LightSmart.ico,App.ico",
        '/resource:src\Setup.xaml,Setup.xaml',"/resource:$out\App.png,App.png",'/resource:src\ProductSignalOff.png,Light.png','/resource:src\ProductSignalRing24.png,Ring.png',
        "/r:$framework\WPF\PresentationFramework.dll","/r:$framework\WPF\PresentationCore.dll",
        "/r:$framework\WPF\WindowsBase.dll","/r:$framework\System.Xaml.dll","/r:$framework\System.Web.Extensions.dll",
        'src\Setup.cs','src\Ring.cs')
    foreach ($name in @('__main__.py','device.py','configurator.py','live.py','resume.py','ring_desktop.py','ring_client.py','task_details.py','events.py','client.py','instructions.json')) {
        Copy-Item -LiteralPath "src\$name" -Destination $app
    }
    $entries = foreach ($file in Get-ChildItem -LiteralPath $app -Recurse -File | Sort-Object FullName) {
        $relative = $file.FullName.Substring($app.Length + 1).Replace('\','/')
        (Get-SignalDigest $file.FullName) + '  ' + $relative
    }
    $manifest = Join-Path $app 'SHA256SUMS.txt'
    [IO.File]::WriteAllLines($manifest, [string[]]$entries, [Text.Encoding]::ASCII)
    $payload = Join-Path $work 'Payload.zip'
    $zip = [IO.Compression.ZipFile]::Open($payload,[IO.Compression.ZipArchiveMode]::Create)
    try {
        foreach ($file in Get-ChildItem -LiteralPath $app -Recurse -File | Sort-Object FullName) {
            $entry = $file.FullName.Substring($app.Length + 1).Replace('\','/')
            [void][IO.Compression.ZipFileExtensions]::CreateEntryFromFile($zip,$file.FullName,$entry)
        }
    } finally { $zip.Dispose() }
    $code = 'static class Payload { public const string Hash="' + (Get-SignalDigest $payload) +
            '"; public const string Manifest="' + (Get-SignalDigest $manifest) +
            '"; public static readonly string[] Previous=new string[0]; }'
    [IO.File]::WriteAllText("$work\Payload.cs",$code,[Text.Encoding]::ASCII)
    Invoke-SignalCompile @('/target:winexe',"/win32icon:$out\LightSmart.ico",'/win32manifest:app.manifest',
        "/out:$out\SignalSetup.exe","/resource:$out\Payload.zip,Payload.zip",'/r:System.IO.Compression.dll',
        '/r:System.Windows.Forms.dll','/r:Microsoft.CSharp.dll','Installer.cs',"$out\Payload.cs")
    $package = Join-Path $work 'SignalSetup.exe'
    Write-Output "Local build: $package"
    if ($Install) {
        Invoke-SignalProgram $package @('--install')
        Invoke-SignalProgram $package @('--verify')
        Write-Output 'Installation verified. No Codex hooks were added or approved.'
    }
} finally { Pop-Location }
