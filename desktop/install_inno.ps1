# Official stable 7.1.1 asset; digest verified against GitHub release metadata.
# Version 7 supports long source AND installed paths for reference datasets.
$ErrorActionPreference = 'Stop'
$Uri = 'https://github.com/jrsoftware/issrc/releases/download/is-7_1_1/innosetup-7.1.1-x64.exe'
$ExpectedHash = '8a5a6711c3766a6e5fb74f280ba0e3551e719ce94538d901fdbd1f8f9920b3f0'
$Installer = Join-Path $env:RUNNER_TEMP 'innosetup-7.1.1-x64.exe'
$InstallDir = Join-Path $env:RUNNER_TEMP ('spectra-inno-' + [guid]::NewGuid().ToString())
try {
    Invoke-WebRequest -Uri $Uri -OutFile $Installer
    if ((Get-FileHash -LiteralPath $Installer -Algorithm SHA256).Hash.ToLowerInvariant() -ne $ExpectedHash) {
        throw 'Inno Setup download checksum mismatch'
    }
    $Process = Start-Process -FilePath $Installer -ArgumentList '/VERYSILENT', '/SUPPRESSMSGBOXES', '/NORESTART', '/SP-', '/CURRENTUSER', "/DIR=`"$InstallDir`"" -WindowStyle Hidden -Wait -PassThru
    if ($Process.ExitCode -ne 0) { throw 'Inno Setup installation failed' }
    # ISCC's PE version resource is not the compiler engine version. Bind the
    # build to the fresh installation of the checksum-verified asset instead.
    $Compiler = Join-Path $InstallDir 'ISCC.exe'
    if (-not (Test-Path -LiteralPath $Compiler -PathType Leaf)) { throw 'Pinned Inno compiler missing' }
    $env:INNO_ISCC_PATH = $Compiler
    "INNO_ISCC_PATH=$Compiler" | Out-File -FilePath $env:GITHUB_ENV -Encoding utf8 -Append
} finally {
    Remove-Item -LiteralPath $Installer -Force -ErrorAction SilentlyContinue
}
