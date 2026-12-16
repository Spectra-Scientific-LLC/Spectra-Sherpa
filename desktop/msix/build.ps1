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
Assert-RehearsalBinary $Installer 'fba79dc76195b47af8267031eceef87ea7375f5c07bc1e96578dbb40694e4674'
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
$package = "$Output\SpectraSherpa-1.7.11.0-x64.msix"
& $makeappx.FullName pack /d $stage.FullName /p $package /o
if ($LASTEXITCODE) { throw 'MSIX validation or packing failed' }
& $makeappx.FullName unpack /p $package /d "$work\roundtrip" /o
if ($LASTEXITCODE) { throw 'MSIX unpack failed' }
$app = "$work\roundtrip\app"
Assert-RehearsalBinary "$app\SpectraSherpa.exe" '5f629c8dcbf7796a89cb8c2443ec01188165166d515cb4446bf0eba4e695c011'
Assert-RehearsalBinary "$app\resources\backend\SpectraSherpa.exe" 'b9bb1d3e2dcd85cf192e710a66c12a0311b9bb77e550f1706614759c49fa53e4'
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
    source = '3e67b59d675f832099efd0048fb3527bac2ba74d'
    packaging = $env:GITHUB_SHA
    installer = (Get-FileHash $Installer).Hash
    package = (Get-FileHash $package).Hash
    sdk = $makeappx.Directory.Parent.Name
} | ConvertTo-Json | Set-Content "$Output\receipt.json"
Get-Content "$Output\receipt.json"
