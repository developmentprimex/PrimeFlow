$ErrorActionPreference = 'Stop'

$sha = $env:GITHUB_SHA
$artifactId = $env:FRONTEND_ARTIFACT_ID
if ($sha -notmatch '^[a-f0-9]{40}$' -or $artifactId -notmatch '^\d+$') {
    throw 'Missing frontend artifact identity.'
}

$name = "frontend-$sha"
$url = "$env:GITHUB_API_URL/repos/$env:GITHUB_REPOSITORY/actions/artifacts/$artifactId"
$headers = @{ Authorization = "Bearer $env:GH_TOKEN"; Accept = 'application/vnd.github+json' }
$artifact = Invoke-RestMethod -Uri $url -Headers $headers -TimeoutSec 20
if ($artifact.name -ne $name -or $artifact.expired -or $artifact.digest -notmatch '^sha256:[a-f0-9]{64}$') {
    throw 'GitHub returned unexpected frontend artifact metadata.'
}

$wrapperPath = Join-Path $env:RUNNER_TEMP "$name.download"
$pendingPath = Join-Path $env:RUNNER_TEMP "$name.pending"
$archivePath = Join-Path $env:RUNNER_TEMP "$name.zip"
Add-Type -AssemblyName System.IO.Compression.FileSystem

try {
    for ($attempt = 1; $attempt -le 3; $attempt++) {
        & curl.exe --fail --silent --location --connect-timeout 10 --max-time 80 --proto '=https' --proto-redir '=https' `
            --header "Authorization: Bearer $env:GH_TOKEN" --output $wrapperPath "$url/zip"
        if ($LASTEXITCODE -eq 0 -and (Test-Path -LiteralPath $wrapperPath)) {
            $digest = (Get-FileHash -LiteralPath $wrapperPath -Algorithm SHA256).Hash
            if ("sha256:$digest" -eq $artifact.digest) { break }
        }
        if ($attempt -eq 3) { throw 'Frontend download failed checksum verification after three attempts.' }
        Write-Warning "Frontend artifact transfer failed verification on attempt $attempt. Retrying."
    }

    $wrapper = [IO.Compression.ZipFile]::OpenRead($wrapperPath)
    try {
        $entry = $wrapper.GetEntry("$name.zip")
        if (-not $entry -or $entry.Length -eq 0) { throw 'Frontend package is missing or empty.' }
        [IO.Compression.ZipFileExtensions]::ExtractToFile($entry, $pendingPath, $true)
    } finally { $wrapper.Dispose() }

    $archive = [IO.Compression.ZipFile]::OpenRead($pendingPath)
    try {
        $stamp = $archive.GetEntry('.release-sha')
        if (-not $stamp -or -not $archive.GetEntry('server.js')) { throw 'Frontend package is incomplete.' }
        $reader = [IO.StreamReader]::new($stamp.Open())
        try {
            if ($reader.ReadToEnd().Trim() -ne $sha) { throw 'Frontend package release SHA mismatch.' }
        } finally { $reader.Dispose() }
    } finally { $archive.Dispose() }

    Move-Item -LiteralPath $pendingPath -Destination $archivePath -Force
    Write-Output "Verified frontend artifact $artifactId for $sha."
} finally {
    foreach ($file in @($wrapperPath, $pendingPath)) {
        if (Test-Path -LiteralPath $file) { Remove-Item -LiteralPath $file -Force }
    }
}
