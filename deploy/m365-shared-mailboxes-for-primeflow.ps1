<#
  Finds every shared mailbox one account (default development@primexeu.com) has Full Access to,
  tags it for the "PrimeFlow Mail" app and writes the list as CSV for PrimeFlow's
  "Qasja në email -> Shto disa njëherësh".

  The app reads only mailboxes tagged CustomAttribute1 = PrimeFlow (see the Exchange
  management scope "PrimeFlow Shared Mailboxes"). Who sees which mailbox is then set in PrimeFlow.

  Run as an Exchange or Global admin:
    Connect-ExchangeOnline -UserPrincipalName admin@primexks.onmicrosoft.com
    .\m365-shared-mailboxes-for-primeflow.ps1            # shows what it would tag, changes nothing
    .\m365-shared-mailboxes-for-primeflow.ps1 -Apply     # tags them and writes the CSV
#>
param(
    [string]$Member = 'development@primexeu.com',
    [string]$OutFile = (Join-Path (Get-Location) 'primeflow-shared-mailboxes.csv'),
    [switch]$Apply
)

$ErrorActionPreference = 'Stop'

if (-not (Get-Command Get-Mailbox -ErrorAction SilentlyContinue)) {
    throw 'Lidhu më parë: Connect-ExchangeOnline -UserPrincipalName <admin>'
}
if (-not (Get-Command New-ManagementScope -ErrorAction SilentlyContinue)) {
    throw 'Llogaria e lidhur nuk është admin në Exchange. Lidhu me llogarinë admin.'
}

$shared = @(Get-Mailbox -RecipientTypeDetails SharedMailbox -ResultSize Unlimited)
Write-Host "Shared mailbox-a gjithsej: $($shared.Count). Po kontrolloj qasjen e $Member..." -ForegroundColor Cyan

$rows = foreach ($mbx in $shared) {
    $perm = Get-MailboxPermission -Identity $mbx.Identity -User $Member -ErrorAction SilentlyContinue |
        Where-Object { $_.AccessRights -contains 'FullAccess' -and -not $_.Deny }
    if (-not $perm) { continue }

    $current = [string]$mbx.CustomAttribute1
    $state = if ($current -eq 'PrimeFlow') { 'tashmë' }
             elseif ($current) { "kalohet: CustomAttribute1 = '$current'" }
             else { 'do të shënohet' }

    if ($Apply -and $state -eq 'do të shënohet') {
        Set-Mailbox -Identity $mbx.Identity -CustomAttribute1 PrimeFlow
        $state = 'u shënua'
    }

    [pscustomobject]@{
        email        = [string]$mbx.PrimarySmtpAddress
        display_name = [string]$mbx.DisplayName
        state        = $state
    }
}

$rows = @($rows | Sort-Object display_name)
$rows | Format-Table -AutoSize

$skipped = @($rows | Where-Object { $_.state -like 'kalohet*' })
if ($skipped) {
    Write-Warning "$($skipped.Count) mailbox-a e përdorin CustomAttribute1 për diçka tjetër dhe nuk u prekën. PrimeFlow nuk i lexon ato."
}

if ($Apply) {
    $rows | Where-Object { $_.state -notlike 'kalohet*' } |
        Select-Object email, display_name |
        Export-Csv -Path $OutFile -NoTypeInformation -Encoding UTF8
    Write-Host "`nU ruajt: $OutFile" -ForegroundColor Green
    Write-Host 'Në PrimeFlow: Qasja në email -> Shto disa njëherësh -> ngjit përmbajtjen e CSV-së.' -ForegroundColor Green
    Write-Host 'Leja e re në Exchange mund të dojë deri në 30 minuta para se PrimeFlow t''i lexojë.' -ForegroundColor Yellow
} else {
    Write-Host "`nProvë: asgjë nuk u ndryshua. Ekzekuto me -Apply për t'i shënuar dhe për të ruajtur CSV-në." -ForegroundColor Magenta
}
