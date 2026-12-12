# Paste this block into regular PowerShell on the computer running Sherpa.
& {
    $ErrorActionPreference = 'Stop'
    $projectId = '__PROJECT_ID__'
    $serverName = "spectra-sherpa-project-$projectId"
    $pluginName = "sherpa-project-$projectId"
    $market = "sherpa-local-$projectId"
    $root = Join-Path $env:LOCALAPPDATA "SpectraSherpaPlugins\$market"
    $plugin = Join-Path $root "plugins\$pluginName"
    $node = (Get-Command node.exe -CommandType Application -ErrorAction Stop | Select-Object -First 1).Source
    $codex = (Get-Command codex.exe -CommandType Application -ErrorAction Stop | Select-Object -First 1).Source
    $configFile = (Read-Host 'Enter the full path to the saved Sherpa JSON or your Claude config').Trim().Trim('"')
    $configFile = (Get-Item -LiteralPath $configFile).FullName
    $entry = (Get-Content -Raw -LiteralPath $configFile | ConvertFrom-Json).mcpServers.$serverName
    if (!$entry.env.SPECTRA_INSPECTION_CREDENTIAL) { throw "Missing $serverName in the selected file." }

    function Write-Json($file, $value) {
        [IO.File]::WriteAllText($file, ($value | ConvertTo-Json -Depth 10))
    }
    New-Item -ItemType Directory -Force -Path "$plugin\.codex-plugin","$root\.agents\plugins" | Out-Null
    # Only the path is stored in the plugin. Read the current grant at launch.
    $launcher = @'
const fs = require('node:fs');
const path = require('node:path');
const {spawn} = require('node:child_process');
const [file, id] = process.argv.slice(2);
const server = JSON.parse(fs.readFileSync(file, 'utf8').replace(/^\uFEFF/, '')).mcpServers?.['spectra-sherpa-project-' + id];
const exe = path.join(process.env.LOCALAPPDATA, 'Programs', 'SpectraSherpa', 'resources', 'backend', 'SpectraSherpa.exe');
const a = server?.args;
if (server?.command?.toLowerCase() !== exe.toLowerCase() || !Array.isArray(a) || a.length !== 7 ||
    a[0] !== 'mcp' || a[1] !== '--workbench-url' || !/^http:\/\/127\.0\.0\.1:\d+\/?$/.test(a[2]) ||
    a[3] !== '--project-id' || a[4] !== id || a[5] !== '--client-id' || !/^[0-9a-f-]{36}$/i.test(a[6]) ||
    !server.env?.SPECTRA_INSPECTION_CREDENTIAL) throw Error('Expected the local Windows Sherpa connection for project ' + id);
const child = spawn(exe, a, {stdio:'inherit', windowsHide:true, env:{...process.env, SPECTRA_INSPECTION_CREDENTIAL:server.env.SPECTRA_INSPECTION_CREDENTIAL}});
child.on('exit', code => process.exit(code ?? 1));
'@
    [IO.File]::WriteAllText("$plugin\launch.cjs", $launcher)
    Write-Json "$plugin\.codex-plugin\plugin.json" @{
        name=$pluginName; version='0.1.0'; description="Read local Sherpa project $projectId"
        mcpServers='./.mcp.json'; interface=@{displayName="Sherpa Project $projectId"}
    }
    Write-Json "$plugin\.mcp.json" @{mcpServers=@{sherpa=@{command=$node; args=@("$plugin\launch.cjs",$configFile,$projectId)}}}
    Write-Json "$root\.agents\plugins\marketplace.json" @{
        name=$market; interface=@{displayName="Local Sherpa Project $projectId"}
        plugins=@(@{name=$pluginName; source=@{source='local'; path="./plugins/$pluginName"}
            policy=@{installation='AVAILABLE'; authentication='ON_INSTALL'}; category='Productivity'})
    }
    & $codex plugin marketplace add $root
    if ($LASTEXITCODE -ne 0) { throw 'Could not register the local marketplace.' }
    & $codex plugin add "$pluginName@$market"
    if ($LASTEXITCODE -ne 0) { throw 'Could not install the local plugin.' }
}
