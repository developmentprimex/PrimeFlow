param([Parameter(Mandatory)][ValidateSet('Plan','Activate')][string]$Phase)
$ErrorActionPreference = 'Stop'
$stateDir = Join-Path $env:PM2_HOME 'primeflow-deploy'
$assistant = 'primeflow-mcp-assistant'
$mentions = 'primeflow-ga-discord-mentions'
$env:APP_TIMEZONE = 'Europe/Budapest'
$env:PRIMEFLOW_REPORT_TIMEZONE = 'Europe/Tirane'
$env:APP_BUILD_SHA = $env:GITHUB_SHA

function Get-ReleaseFingerprint([string[]]$Files, [string]$Settings) {
    $tree = @(git ls-tree -r HEAD -- @Files)
    if ($LASTEXITCODE -ne 0) { throw 'Cannot inspect the GA assistant release files.' }
    $config = @(Select-String -LiteralPath 'backend/.env' -Pattern "^\s*($Settings)\s*=" |
        Select-Object -ExpandProperty Line)
    # Persist only the fingerprint. Some of the settings contain credentials.
    $data = [Text.Encoding]::UTF8.GetBytes(($tree + $config -join "`n"))
    $sha = [Security.Cryptography.SHA256]::Create()
    try { return [Convert]::ToBase64String($sha.ComputeHash($data)) } finally { $sha.Dispose() }
}

function Get-ServiceProcessId([string]$Name) {
    $result = @(pm2.cmd pid $Name)
    if ($LASTEXITCODE -ne 0) { throw "Cannot read PM2 process ID for $Name." }
    $processId = $result | Where-Object { "$_".Trim() -match '^[1-9][0-9]*$' } | Select-Object -Last 1
    return [int]$processId
}

function Test-AssistantListener([int]$ProcessId) {
    if ($ProcessId -le 0) { return $false }
    foreach ($listener in (Get-NetTCPConnection -LocalAddress '127.0.0.1' -LocalPort 8011 -State Listen -ErrorAction SilentlyContinue)) {
        if ($listener.OwningProcess -eq $ProcessId -or
            (Get-CimInstance Win32_Process -Filter "ProcessId = $($listener.OwningProcess)").ParentProcessId -eq $ProcessId) {
            return $true
        }
    }
    return $false
}

function Test-OAuthChallenge([string]$Url) {
    try {
        Invoke-WebRequest -Uri $Url -Method Post -Body '{}' -ContentType 'application/json' -UseBasicParsing -TimeoutSec 5 | Out-Null
    } catch {
        $response = $_.Exception.Response
        return ($response -and [int]$response.StatusCode -eq 401 -and
            "$($response.Headers['WWW-Authenticate'])" -match 'resource_metadata=')
    }
    return $false
}

function Sync-Service([string]$Name, [bool]$Enabled, [string]$Fingerprint, [string]$Marker) {
    if (-not $Enabled) {
        cmd /d /c "pm2.cmd delete $Name 2>NUL" | Out-Host
        if (Get-ServiceProcessId $Name) { throw "$Name is still running after being disabled." }
        [IO.File]::Delete($Marker)
        return
    }
    $processId = Get-ServiceProcessId $Name
    # The gateway can respond slowly after an API cutover. Retry readiness
    # below so a slow probe cannot interrupt an existing MCP session.
    if ($processId -le 0 -or -not (Test-Path -LiteralPath $Marker) -or
        (Get-Content -Raw -LiteralPath $Marker).Trim() -ne $Fingerprint) {
        pm2.cmd startOrRestart backend/ecosystem.config.cjs --only $Name --update-env | Out-Host
        if ($LASTEXITCODE -ne 0) { throw "Unable to start $Name." }
    }
    for ($attempt = 0; $attempt -lt 20; $attempt++) {
        $processId = Get-ServiceProcessId $Name
        $ready = if ($Name -eq $assistant) {
            (Test-AssistantListener $processId) -and
                (Test-OAuthChallenge 'http://127.0.0.1:8011/mcp') -and
                (Test-OAuthChallenge 'https://mcp-flow.primexeu.com/mcp')
        } else { $processId -gt 0 }
        if ($ready) {
            [IO.File]::WriteAllText($Marker, $Fingerprint)
            Write-Host "$Name ready."
            return
        }
        Start-Sleep -Seconds 2
    }
    throw "$Name failed readiness checks."
}

$assistantEnabled = $env:MCP_ASSISTANT_ENABLED -eq 'true'
$assistantMarker = Join-Path $stateDir "$assistant.release"
$assistantFingerprint = Get-ReleaseFingerprint @(
    'backend/ecosystem.config.cjs', 'backend/mcp_server.py', 'backend/requirements-mcp-assistant.txt',
    'backend/app/schemas/ga_discord_mentions.py', 'backend/app/services/ga_note_task.py',
    'backend/app/services/ga_discord_attachment_content.py'
) 'APP_TIMEZONE|PRIMEFLOW_REPORT_TIMEZONE|PRIMEFLOW_WEB_BASE_URL|PRIMEFLOW_MCP_TIMEOUT|MCP_ASSISTANT_INTERNAL_SECRET|MCP_ASSISTANT_RESOURCE_URL|OAUTH_ISSUER_URL'

if ($Phase -eq 'Plan') {
    $prepare = $assistantEnabled -and (-not (Test-Path 'backend/.venv-mcp-assistant/Scripts/python.exe') -or
        -not (Test-Path -LiteralPath $assistantMarker) -or
        (Get-Content -Raw -LiteralPath $assistantMarker).Trim() -ne $assistantFingerprint)
    "prepare=$($prepare.ToString().ToLowerInvariant())" | Out-File -FilePath $env:GITHUB_OUTPUT -Append -Encoding utf8
    return
}

$python = 'C:\Users\Administrator\AppData\Local\Programs\Python\Python313\python.exe'
Push-Location backend
try {
    $gateway = & $python -m scripts.check_ga_assistant_gateway
    if ($LASTEXITCODE -ne 0) { throw 'The GA assistant gateway checks failed.' }
} finally { Pop-Location }
Sync-Service $assistant $assistantEnabled $assistantFingerprint $assistantMarker
$mentionsFingerprint = Get-ReleaseFingerprint @(
    'backend/ecosystem.config.cjs', 'backend/discord_ga_mentions.py', 'backend/requirements.txt',
    'backend/app/config.py', 'backend/app/schemas/ga_discord_mentions.py',
    'backend/app/services/ga_discord_mentions.py', 'backend/app/services/ga_discord_channel_archive.py',
    'backend/app/services/discord_private_channels.py'
) 'GA_DISCORD_MENTIONS_BOT_TOKEN|GA_DISCORD_USER_ID|GA_DISCORD_MENTIONS_BACKFILL_HOURS|DISCORD_GUILD_ID|DISCORD_GA_REPLIES_CHANNEL_ID|GA_DISCORD_POST_CHANNEL_ID|JWT_SECRET'
Sync-Service $mentions ($gateway -contains 'discord_mentions_enabled') $mentionsFingerprint (Join-Path $stateDir "$mentions.release")
