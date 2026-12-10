$ErrorActionPreference = 'Stop'
$root = 'B:\02_PRIMEFLOW\.PRIMEXEU.COM'
$env:PATH="$root\ops\bin;$root\runtime\node;$root\runtime\Python313;$root\runtime\ffmpeg;"+$env:PATH
$env:PM2_HOME="$root\ops\pm2"
$env:RUNNER_TRACKING_ID=''
$env:PRIMEFLOW_GATEWAY_STATE="$root\ops\gateway-state"
$shareCredential=Import-Clixml -LiteralPath "$root\ops\source-share.credential.xml"
& "$env:SystemRoot\System32\cmdkey.exe" '/add:192.168.10.8' ('/user:'+$shareCredential.UserName) ('/pass:'+$shareCredential.GetNetworkCredential().Password) > "$root\logs\file-credential-status.log"
if($LASTEXITCODE -ne 0){throw 'Application file access credential initialization failed'}
New-PSDrive -Name PrimeFlowFiles -PSProvider FileSystem -Root '\\192.168.10.8\FILES' -Credential $shareCredential -Scope Script | Out-Null
$node="$root\runtime\node\node.exe"
$pm2="$root\runtime\pm2\node_modules\pm2\bin\pm2"
# Every successful deployment saves its actual release directories. Never
# reapply the migration's static ecosystem after a reboot.
$arguments = if(Test-Path -LiteralPath "$env:PM2_HOME\dump.pm2") { @('resurrect') }
             else { @('startOrRestart', "$root\ops\production.config.cjs", '--update-env') }
$ErrorActionPreference='Continue'
& $node $pm2 @arguments >> "$root\logs\supervisor.log" 2>&1
if($LASTEXITCODE -ne 0){throw 'Production startup failed'}
while($true){
    Start-Sleep -Seconds 15
    $daemonPidFile="$env:PM2_HOME\pm2.pid"
    $alive=$false
    if(Test-Path -LiteralPath $daemonPidFile){
        $daemonProcess=Get-Process -Id ([int](Get-Content -LiteralPath $daemonPidFile -Raw).Trim()) -ErrorAction SilentlyContinue
        $alive=($null -ne $daemonProcess)
    }
    if(-not $alive){& $node $pm2 resurrect >> "$root\logs\supervisor.log" 2>&1}
}
