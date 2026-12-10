param([switch]$ConfirmPublicRoutes)
$ErrorActionPreference = 'Stop'
$root = 'B:\02_PRIMEFLOW\.PRIMEXEU.COM'
if (-not (Get-NetIPAddress -AddressFamily IPv4 | Where-Object IPAddress -eq '192.168.10.20')) {
    throw 'This gateway is only for the migrated 10.20 production server.'
}
$env:PM2_HOME = "$root\ops\pm2"
$env:PATH = "$root\runtime\node;$root\ops\bin;" + $env:PATH
$env:PRIMEFLOW_GATEWAY_STATE = "$root\ops\gateway-state"
$env:PRIMEFLOW_WEB_GATEWAY_PORT = '13001'
$env:PRIMEFLOW_API_GATEWAY_PORT = '18081'
$env:PRIMEFLOW_MCP_GATEWAY_PORT = '18012'
$env:RUNNER_TRACKING_ID = ''
$node = "$root\runtime\node\node.exe"
$pm2 = "$root\runtime\pm2\node_modules\pm2\bin\pm2"
if (-not (Test-Path -LiteralPath "$env:PM2_HOME\pm2.pid")) { throw 'Existing production daemon required.' }
New-Item -ItemType Directory -Force -Path "$root\ops\bin", $env:PRIMEFLOW_GATEWAY_STATE | Out-Null
# A local CLI shim addresses the existing daemon. No global Node installation
# or second PM2 daemon is introduced.
@('@echo off', "`"$node`" `"$pm2`" %*") | Set-Content -LiteralPath "$root\ops\bin\pm2.cmd" -Encoding ascii
if ($ConfirmPublicRoutes) {
    foreach ($entry in @(@{url='https://primeflow.primexeu.com/login'; port='3000'},
                          @{url='https://api-flow.primexeu.com/health'; port='8080'})) {
        $response = Invoke-WebRequest -Uri ($entry.url + '?gateway-handoff=' + [guid]::NewGuid()) -UseBasicParsing -TimeoutSec 20
        if ($response.StatusCode -ne 200 -or $response.Headers['X-PrimeFlow-Server'] -ne '192.168.10.20' -or
            $response.Headers['X-PrimeFlow-Deployment-Gateway'] -ne 'v2' -or $response.Headers['X-PrimeFlow-Origin'] -ne $entry.port) {
            throw 'Public routes have not moved to the verified parallel deployment gateway.'
        }
    }
    [IO.File]::WriteAllText("$env:PRIMEFLOW_GATEWAY_STATE\deployment-ready", [datetime]::UtcNow.ToString('o'))
    Write-Host 'Public routing verified; production deployment is enabled.'
    return
}
foreach ($port in @(13001,18081,18012,19019)) {
    if (Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue) {
        throw "Parallel gateway port $port already has a listener. Inspect it before changing anything."
    }
}
$config = "$root\ops\Deployment.Caddyfile"
Copy-Item -LiteralPath "$PSScriptRoot\Caddyfile" -Destination $config
$ErrorActionPreference = 'Continue'
& "$root\runtime\caddy.exe" validate --config $config --adapter caddyfile
if ($LASTEXITCODE -ne 0) { throw 'Parallel gateway configuration is invalid.' }
$ErrorActionPreference = 'Stop'
$processConfig = @{
    apps = @(@{name='primeflow-deploy-gateway'; cwd="$root\ops"; script="$root\runtime\caddy.exe";
        args=@('run','--config',$config,'--adapter','caddyfile'); interpreter='none'; autorestart=$true;
        env=@{PRIMEFLOW_GATEWAY_STATE=$env:PRIMEFLOW_GATEWAY_STATE; PRIMEFLOW_WEB_GATEWAY_PORT='13001';
              PRIMEFLOW_API_GATEWAY_PORT='18081'; PRIMEFLOW_MCP_GATEWAY_PORT='18012'; RUNNER_TRACKING_ID=''};
        out_file="$root\logs\deploy-gateway.out.log"; error_file="$root\logs\deploy-gateway.err.log"})
}
$processConfig | ConvertTo-Json -Depth 8 | Set-Content -LiteralPath "$root\ops\deployment-gateway.config.json" -Encoding ascii
& $node $pm2 start "$root\ops\deployment-gateway.config.json"
if ($LASTEXITCODE -ne 0) { throw 'Parallel gateway failed to start.' }
foreach ($entry in @(@{port=13001;path='/login'}, @{port=18081;path='/health'})) {
    $ready = $false
    for ($attempt=0; $attempt -lt 20; $attempt++) {
        try {
            $response=Invoke-WebRequest -Uri "http://127.0.0.1:$($entry.port)$($entry.path)" -UseBasicParsing -TimeoutSec 3
            if ($response.StatusCode -eq 200 -and $response.Headers['X-PrimeFlow-Deployment-Gateway'] -eq 'v2') { $ready=$true; break }
        } catch { Start-Sleep -Seconds 1 }
    }
    if (-not $ready) { throw 'Parallel gateway did not become ready. Existing gateway remains active.' }
}
& $node $pm2 save
if ($LASTEXITCODE -ne 0) { throw 'Could not save the parallel gateway.' }
Write-Host 'Parallel gateway ready. Existing web, API and gateway were not stopped.'
Write-Host 'Cloudflare tunnel routes must now use 13001 for web and 18081 for API; then run -ConfirmPublicRoutes.'
