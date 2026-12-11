# Exercise compiler AND installer long-path support before the full bundle.
param([string]$Compiler = $env:INNO_ISCC_PATH)
$ErrorActionPreference = 'Stop'
if (-not (Test-Path -LiteralPath $Compiler)) { throw 'Inno compiler is required' }
$Root = Join-Path ([System.IO.Path]::GetTempPath()) ('spectra-path-probe-' + [guid]::NewGuid().ToString('N'))
$Source = Join-Path $Root ('source\' + ('s' * 120))
$Install = Join-Path $Root ('installed\' + ('i' * 120))
$Name = ('reference-' + ('r' * 90) + '.txt')
New-Item -ItemType Directory -Force $Source | Out-Null
$Payload = Join-Path $Source $Name
$Expected = Join-Path $Install $Name
'long-path packaging probe' | Set-Content -LiteralPath $Payload
if ($Payload.Length -lt 260 -or $Expected.Length -lt 260) { throw 'Probe paths are too short' }
$Script = Join-Path $Root 'probe.iss'
@"
[Setup]
AppName=Spectra packaging path probe
AppVersion=1
DefaultDirName=$Install
PrivilegesRequired=lowest
Uninstallable=no
OutputDir=$Root
OutputBaseFilename=probe
Compression=none
DisableWelcomePage=yes
[Files]
Source: "$Payload"; DestDir: "{app}"; Flags: ignoreversion
"@ | Set-Content -LiteralPath $Script -Encoding utf8
& $Compiler /Q $Script
if ($LASTEXITCODE -ne 0) { throw 'Long-path compilation failed' }
$Process = Start-Process -FilePath (Join-Path $Root 'probe.exe') -ArgumentList '/VERYSILENT', '/SUPPRESSMSGBOXES', '/NORESTART', '/SP-' -WindowStyle Hidden -Wait -PassThru
if ($Process.ExitCode -ne 0) { throw 'Long-path installation failed' }
if ((Get-FileHash -LiteralPath $Payload).Hash -ne (Get-FileHash -LiteralPath $Expected).Hash) { throw 'Long-path installed data differs' }
@{ passed = $true; source_length = $Payload.Length; installed_length = $Expected.Length } | ConvertTo-Json -Compress
