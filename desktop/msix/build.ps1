# Run only on a clean disposable Windows build machine with the Windows SDK.
param([Parameter(Mandatory)][string]$Installer, [Parameter(Mandatory)][string]$Output)
$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest
$Installer = (Resolve-Path -LiteralPath $Installer).Path
$Output = (New-Item -ItemType Directory -Path $Output).FullName
$work = (New-Item -ItemType Directory -Path (Join-Path $env:TEMP ([guid]::NewGuid().ToString('N')))).FullName
$stage = New-Item -ItemType Directory "$work\stage"
$makeappx = Get-ChildItem 'C:\Program Files (x86)\Windows Kits\10\bin\10.*\x64\makeappx.exe' |
    Sort-Object { [version]$_.Directory.Parent.Name } -Descending | Select-Object -First 1
if (!$makeappx) { throw 'Windows SDK MakeAppx required' }

function Assert-RehearsalBinary([string]$Path, [string]$Hash) {
    if ((Get-FileHash -LiteralPath $Path).Hash -ne $Hash) { throw "Wrong rehearsal binary: $Path" }
    $sig = Get-AuthenticodeSignature -LiteralPath $Path
    if ($sig.Status -ne 'Valid' -or $sig.SignerCertificate.Thumbprint -ne '97E1ABB50558FC6623C4F187F2EBE1F1F335A51F') {
        throw "Unexpected signature: $Path"
    }
}
Assert-RehearsalBinary $Installer '5b740020940707adc56f2cdd0cb9b0ffe522524a84930d3b878cecce92d22dc1'
if (Test-Path "$env:LOCALAPPDATA\Programs\SpectraSherpa") { throw 'Use a clean runner' }
$install = Start-Process $Installer -ArgumentList '/VERYSILENT','/SUPPRESSMSGBOXES','/NORESTART','/SP-',"/DIR=`"$work\installed`"" -Wait -PassThru
if ($install.ExitCode) { throw "Inno install failed: $($install.ExitCode)" }
# The Store handles uninstall. Exclude only Inno's top-level uninstall files.
New-Item -ItemType Directory "$stage\app" | Out-Null
Get-ChildItem "$work\installed" -Force | Where-Object Name -NotMatch '^unins\d+\.(exe|dat|msg)$' |
    Copy-Item -Destination "$stage\app" -Recurse -Force
Copy-Item "$PSScriptRoot\AppxManifest.xml" $stage
python "$PSScriptRoot/assets.py" "$stage\Assets"
if ($LASTEXITCODE) { throw 'Icon generation failed' }
$package = "$Output\SpectraSherpa-1.7.8.0-x64.msix"
& $makeappx.FullName pack /d $stage.FullName /p $package /o
if ($LASTEXITCODE) { throw 'MSIX validation or packing failed' }
& $makeappx.FullName unpack /p $package /d "$work\roundtrip" /o
if ($LASTEXITCODE) { throw 'MSIX unpack failed' }
$app = "$work\roundtrip\app"
Assert-RehearsalBinary "$app\SpectraSherpa.exe" '044b0ea30dd74421fddc87dafd9d3555f341902ba58a202554685da5a3fc4683'
Assert-RehearsalBinary "$app\resources\backend\SpectraSherpa.exe" 'b70a65fa0a9a586155430e12b381d5873eee0538700a742184d6ea0fe6de62bd'
if (!(Test-Path "$app\resources\backend\_internal\spectra_sherpa\static\desktop-help\search\search_index.json")) { throw 'Offline help missing' }
node "$PSScriptRoot/../electron/hardened-smoke.cjs" "$app\SpectraSherpa.exe"
if ($LASTEXITCODE) { throw 'Unpacked desktop startup failed' }
$env:PYTHONPATH = (Resolve-Path "$PSScriptRoot/../../src").Path
python "$PSScriptRoot/../verify_mcp_adapter.py" "$app\resources\backend\SpectraSherpa.exe" --output "$Output\mcp.json"
if ($LASTEXITCODE) { throw 'Unpacked MCP smoke failed' }
@{
    scope = 'unsigned_store_upload_unpacked_smoke'
    source = '64a5d52b06ef7278d6b7a0ba53f80abd779e35b7'
    packaging = $env:GITHUB_SHA
    installer = (Get-FileHash $Installer).Hash
    package = (Get-FileHash $package).Hash
    sdk = $makeappx.Directory.Parent.Name
} | ConvertTo-Json | Set-Content "$Output\receipt.json"
Get-Content "$Output\receipt.json"
