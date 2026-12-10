$ErrorActionPreference = 'Stop'
$root = $env:PRIMEFLOW_ROOT
$workspace = Get-Item -LiteralPath $env:GITHUB_WORKSPACE
$workspacePath = if ($workspace.LinkType -eq 'Junction') { @($workspace.Target)[0] } else { $workspace.FullName }
if (-not $root -or $env:RUNNER_NAME -ne 'primex-server' -or $workspacePath.TrimEnd('\') -ine "$root\app") {
    throw 'The production runner workspace must be the installed app directory on 10.20.'
}
if (-not (Get-NetIPAddress -AddressFamily IPv4 | Where-Object IPAddress -eq '192.168.10.20')) {
    throw 'This production workflow can run only on 192.168.10.20.'
}
foreach ($path in @('runtime\Python313\python.exe', 'runtime\node\node.exe',
                     'runtime\PostgreSQL16\bin\pg_dump.exe', 'runtime\PostgreSQL16\bin\pg_restore.exe',
                     'runtime\pm2\node_modules\pm2\bin\pm2', 'ops\pm2\pm2.pid',
                     'ops\backend-production.env', 'ops\gateway-state\deployment-ready')) {
    if (-not (Test-Path -LiteralPath (Join-Path $root $path))) { throw "Production preflight missing: $path" }
}
foreach ($service in @('PrimeFlowPostgreSQL16', 'PrimeFlowCache')) {
    if ((Get-Service -Name $service -ErrorAction Stop).Status -ne 'Running') {
        throw "Required production service is not running: $service"
    }
}
foreach ($directory in @('runtime\node', 'runtime\Python313', 'runtime\ffmpeg', 'ops\bin')) {
    (Join-Path $root $directory) | Out-File -LiteralPath $env:GITHUB_PATH -Append -Encoding utf8
}
# Before builds or database changes, verify that the live gateway is ready for
# the existing standby/drain protocol. Installation is a separate live handoff.
. "$PSScriptRoot\origins.ps1"
foreach ($surface in @('web', 'api')) {
    $route = Get-PrimeFlowRoute $surface
    Test-PrimeFlowOrigin $surface $route.port -Public
}
Write-Host 'Production deployment target verified: 192.168.10.20'
