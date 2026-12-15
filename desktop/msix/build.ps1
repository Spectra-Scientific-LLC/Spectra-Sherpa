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
    if ($sig.Status -ne 'Valid' -or $sig.SignerCertificate.Thumbprint -ne '416C6D50AAB47E88CC5D401A000477F1EC4AA159') {
        throw "Unexpected signature: $Path"
    }
}
Assert-RehearsalBinary $Installer 'ae1699075fbba9e5ba50a4a63d8db91591988bf85e8db22b69cc718fe9107114'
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
$package = "$Output\SpectraSherpa-1.7.10.0-x64.msix"
& $makeappx.FullName pack /d $stage.FullName /p $package /o
if ($LASTEXITCODE) { throw 'MSIX validation or packing failed' }
& $makeappx.FullName unpack /p $package /d "$work\roundtrip" /o
if ($LASTEXITCODE) { throw 'MSIX unpack failed' }
$app = "$work\roundtrip\app"
Assert-RehearsalBinary "$app\SpectraSherpa.exe" '9fa7b0edd1177a431bc821c495b7a62caf8b419fb49affe73f40385f5e28b569'
Assert-RehearsalBinary "$app\resources\backend\SpectraSherpa.exe" 'aa837def55cdb2feac8a24e276f6bd3b7916fc0b8194821b67fa7b8f29edbdd0'
if (!(Test-Path "$app\resources\backend\_internal\spectra_sherpa\static\desktop-help\search\search_index.json")) { throw 'Offline help missing' }
node "$PSScriptRoot/../electron/hardened-smoke.cjs" "$app\SpectraSherpa.exe"
if ($LASTEXITCODE) { throw 'Unpacked desktop startup failed' }
node "$PSScriptRoot/starter.cjs" "$app\resources\backend\SpectraSherpa.exe" | Tee-Object -FilePath "$Output/kaiser.json"
if ($LASTEXITCODE) { throw 'Kaiser publication starter failed after unpacking' }
$env:PYTHONPATH = (Resolve-Path "$PSScriptRoot/../../src").Path
python "$PSScriptRoot/../verify_mcp_adapter.py" "$app\resources\backend\SpectraSherpa.exe" --output "$Output\mcp.json"
if ($LASTEXITCODE) { throw 'Unpacked MCP smoke failed' }
@{
    scope = 'unsigned_store_upload_unpacked_smoke'
    source = 'c09ec14984e3af44d8b622bbe01ae909807aa9d6'
    packaging = $env:GITHUB_SHA
    installer = (Get-FileHash $Installer).Hash
    package = (Get-FileHash $package).Hash
    sdk = $makeappx.Directory.Parent.Name
} | ConvertTo-Json | Set-Content "$Output\receipt.json"
Get-Content "$Output\receipt.json"
