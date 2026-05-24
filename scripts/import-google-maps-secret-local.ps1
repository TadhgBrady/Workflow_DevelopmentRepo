param(
    [string]$Region = "eu-west-1",
    [string[]]$SecretIds = @("yr4-project/staging/api-keys", "yr4-project/prod/api-keys"),
    [string]$DeploymentRepo = "D:\College\yr4\Final Project\yr4-projectdeploymentrepo"
)

$ErrorActionPreference = "Stop"

function Get-DotEnvValue([string]$Name) {
    $line = Get-Content ".env" | Where-Object { $_ -match "^\s*$([regex]::Escape($Name))=" } | Select-Object -Last 1
    if ($null -eq $line) { return "" }
    return (($line -split "=", 2)[1]).Trim()
}

function Set-DotEnvValue([string]$Name, [string]$Value) {
    $lines = Get-Content ".env"
    $found = $false
    $out = foreach ($line in $lines) {
        if ($line -match "^\s*$([regex]::Escape($Name))=") {
            $found = $true
            "$Name=$Value"
        } else {
            $line
        }
    }
    if (-not $found) { $out += "$Name=$Value" }
    Set-Content ".env" -Value $out -Encoding ascii
}

function Get-JsonProp($Obj, [string]$Name) {
    if ($null -eq $Obj) { return "" }
    $prop = $Obj.PSObject.Properties[$Name]
    if ($null -eq $prop -or $null -eq $prop.Value) { return "" }
    return ([string]$prop.Value).Trim()
}

function Get-LiteralValue([string]$Path, [string]$Name) {
    if (-not (Test-Path $Path)) { return "" }
    $line = Get-Content $Path | Where-Object { $_ -match "^\s*-\s*$([regex]::Escape($Name))=" } | Select-Object -Last 1
    if ($null -eq $line) { return "" }
    return (($line -split "=", 2)[1]).Trim()
}

function Test-GoogleKeyShape([string]$Value) {
    return [bool]($Value -match "^AIza[0-9A-Za-z_-]{20,}$")
}

Write-Host "--- current local .env maps status (masked) ---"
foreach ($name in @("GOOGLE_MAPS_BROWSER_KEY", "GOOGLE_MAPS_SERVER_KEY", "GOOGLE_MAPS_MAP_ID")) {
    $value = Get-DotEnvValue $name
    Write-Host ($name + " present=" + [bool]$value + "; google_key_shape=" + (Test-GoogleKeyShape $value))
}

$browserKey = ""
$serverKey = ""
$mapId = ""
$source = ""

foreach ($secretId in $SecretIds) {
    Write-Host ("--- checking AWS secret: " + $secretId + " ---")
    $raw = aws secretsmanager get-secret-value --region $Region --secret-id $secretId --query SecretString --output text 2>$null
    if ($LASTEXITCODE -ne 0 -or [string]::IsNullOrWhiteSpace($raw)) {
        Write-Host "not available or empty"
        continue
    }

    try {
        $json = $raw | ConvertFrom-Json
    } catch {
        Write-Host "secret string is not JSON"
        continue
    }

    $fields = $json.PSObject.Properties.Name | Sort-Object
    Write-Host ("fields=" + ($fields -join ", "))

    $candidateBrowser = Get-JsonProp $json "GOOGLE_MAPS_BROWSER_KEY"
    $candidateServer = Get-JsonProp $json "GOOGLE_MAPS_SERVER_KEY"
    $candidateApi = Get-JsonProp $json "GOOGLE_MAPS_API_KEY"
    $candidateMapId = Get-JsonProp $json "GOOGLE_MAPS_MAP_ID"

    Write-Host ("browser_key_present=" + [bool]$candidateBrowser + "; browser_key_shape=" + (Test-GoogleKeyShape $candidateBrowser))
    Write-Host ("server_key_present=" + [bool]$candidateServer + "; server_key_shape=" + (Test-GoogleKeyShape $candidateServer))
    Write-Host ("api_key_present=" + [bool]$candidateApi + "; api_key_shape=" + (Test-GoogleKeyShape $candidateApi))
    Write-Host ("map_id_present=" + [bool]$candidateMapId)

    if (-not [string]::IsNullOrWhiteSpace($candidateBrowser)) {
        $browserKey = $candidateBrowser
    } elseif (-not [string]::IsNullOrWhiteSpace($candidateApi)) {
        $browserKey = $candidateApi
    }

    if (-not [string]::IsNullOrWhiteSpace($candidateServer)) {
        $serverKey = $candidateServer
    } elseif (-not [string]::IsNullOrWhiteSpace($candidateApi)) {
        $serverKey = $candidateApi
    } elseif (-not [string]::IsNullOrWhiteSpace($candidateBrowser)) {
        $serverKey = $candidateBrowser
    }

    $mapId = $candidateMapId

    if (-not [string]::IsNullOrWhiteSpace($browserKey) -and -not [string]::IsNullOrWhiteSpace($serverKey)) {
        $source = "AWS Secrets Manager: $secretId"
        break
    }
}

if ([string]::IsNullOrWhiteSpace($browserKey) -or [string]::IsNullOrWhiteSpace($serverKey)) {
    Write-Host "--- checking deployment local kustomization fallback ---"
    $localPath = Join-Path $DeploymentRepo "kubernetes\overlays\local\kustomization.yaml"
    $literalBrowser = Get-LiteralValue $localPath "GOOGLE_MAPS_BROWSER_KEY"
    $literalServer = Get-LiteralValue $localPath "GOOGLE_MAPS_SERVER_KEY"
    $literalApi = Get-LiteralValue $localPath "GOOGLE_MAPS_API_KEY"
    $literalMapId = Get-LiteralValue $localPath "GOOGLE_MAPS_MAP_ID"

    Write-Host ("literal_browser_present=" + [bool]$literalBrowser + "; literal_browser_shape=" + (Test-GoogleKeyShape $literalBrowser))
    Write-Host ("literal_server_present=" + [bool]$literalServer + "; literal_server_shape=" + (Test-GoogleKeyShape $literalServer))
    Write-Host ("literal_api_present=" + [bool]$literalApi + "; literal_api_shape=" + (Test-GoogleKeyShape $literalApi))

    if ([string]::IsNullOrWhiteSpace($browserKey)) {
        if (-not [string]::IsNullOrWhiteSpace($literalBrowser)) { $browserKey = $literalBrowser }
        elseif (-not [string]::IsNullOrWhiteSpace($literalApi)) { $browserKey = $literalApi }
        elseif (-not [string]::IsNullOrWhiteSpace($literalServer)) { $browserKey = $literalServer }
    }

    if ([string]::IsNullOrWhiteSpace($serverKey)) {
        if (-not [string]::IsNullOrWhiteSpace($literalServer)) { $serverKey = $literalServer }
        elseif (-not [string]::IsNullOrWhiteSpace($literalApi)) { $serverKey = $literalApi }
        elseif (-not [string]::IsNullOrWhiteSpace($literalBrowser)) { $serverKey = $literalBrowser }
    }

    if ([string]::IsNullOrWhiteSpace($mapId)) { $mapId = $literalMapId }

    if (-not [string]::IsNullOrWhiteSpace($browserKey) -and -not [string]::IsNullOrWhiteSpace($serverKey)) {
        $source = "deployment local kustomization"
    }
}

if ([string]::IsNullOrWhiteSpace($browserKey) -or [string]::IsNullOrWhiteSpace($serverKey)) {
    throw "No usable Google Maps key was found in AWS Secrets Manager or deployment local config."
}

Set-DotEnvValue "GOOGLE_MAPS_BROWSER_KEY" $browserKey
Set-DotEnvValue "GOOGLE_MAPS_SERVER_KEY" $serverKey
Set-DotEnvValue "GOOGLE_MAPS_MAP_ID" $mapId

Write-Host ("WROTE_SOURCE=" + $source)
Write-Host ("WROTE_BROWSER_KEY_SHAPE=" + (Test-GoogleKeyShape $browserKey))
Write-Host ("WROTE_SERVER_KEY_SHAPE=" + (Test-GoogleKeyShape $serverKey))
Write-Host ("WROTE_MAP_ID_PRESENT=" + [bool]$mapId)