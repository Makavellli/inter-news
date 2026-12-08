# Windows launcher. Run from any directory; configuration stays in the project.
[CmdletBinding()]
param(
    [ValidateRange(1, 65535)]
    [int]$Port = 8765,
    [switch]$NoOpen,
    [switch]$SkipBuild,
    [switch]$PrepareOnly
)

$ErrorActionPreference = 'Stop'

function Get-DependencyHash {
    $sha256 = [System.Security.Cryptography.SHA256]::Create()
    try {
        $hashes = foreach ($file in @('package.json', 'package-lock.json')) {
            $bytes = [System.IO.File]::ReadAllBytes((Join-Path $PWD.Path $file))
            [System.BitConverter]::ToString($sha256.ComputeHash($bytes))
        }
        return $hashes -join ''
    }
    finally { $sha256.Dispose() }
}

function Invoke-CheckedCommand {
    param(
        [string]$Executable,
        [string[]]$Arguments
    )
    & $Executable @Arguments
    if ($LASTEXITCODE -ne 0) {
        throw "$Executable failed (exit code $LASTEXITCODE). See the output above."
    }
}

function Read-LocalJson {
    param([string]$Uri)
    $response = $null
    $reader = $null
    try {
        $request = [System.Net.HttpWebRequest]::Create($Uri)
        $request.Proxy = $null
        $request.Timeout = 2000
        $request.ReadWriteTimeout = 2000
        $request.AllowAutoRedirect = $false
        $response = $request.GetResponse()
        $reader = [System.IO.StreamReader]::new($response.GetResponseStream())
        return ($reader.ReadToEnd() | ConvertFrom-Json)
    }
    catch { return $null }
    finally {
        if ($reader) { $reader.Dispose() }
        if ($response) { $response.Close() }
    }
}

function Test-ExistingWebUI {
    param([int]$ListenPort)
    $baseUrl = "http://127.0.0.1:$ListenPort"
    $health = Read-LocalJson "$baseUrl/api/v1/health"
    if (-not $health -or $health.status -ne 'ok' -or -not $health.instance_id) {
        return $false
    }
    $metadata = Read-LocalJson "$baseUrl/api/v1/meta"
    return [bool]($metadata -and $metadata.version -eq $health.version -and
        $metadata.database_revision -and
        ($metadata.operations | Where-Object { $_.id -eq 'pipeline.run' }))
}

Push-Location -LiteralPath $PSScriptRoot
try {
    if (-not $PrepareOnly) {
        $listener = [System.Net.Sockets.TcpListener]::new(
            [System.Net.IPAddress]::Loopback, $Port
        )
        $listener.ExclusiveAddressUse = $true
        try { $listener.Start() }
        catch {
            if (Test-ExistingWebUI -ListenPort $Port) {
                $url = "http://127.0.0.1:$Port"
                Write-Host "WebUI is already running: $url"
                Write-Host 'Reusing the existing service. Restart it from Model API after code changes.'
                if (-not $NoOpen) { Start-Process -FilePath $url }
                return
            }
            throw "Port $Port is unavailable. Stop the existing server or use -Port 8766."
        }
        finally { $listener.Stop() }
    }

    foreach ($tool in @('uv', 'node', 'npm.cmd')) {
        if (-not (Get-Command $tool -ErrorAction SilentlyContinue)) {
            throw "Missing $tool. Install uv and Node.js 20.19+ and reopen this launcher."
        }
    }

    $nodeVersionText = & node --version
    if ($LASTEXITCODE -ne 0) { throw 'Could not read the Node.js version.' }
    if ([version]$nodeVersionText.Trim().TrimStart('v') -lt [version]'20.19.0') {
        throw "Node.js 20.19+ is required; installed: $nodeVersionText."
    }

    Write-Host '[1/3] Preparing Python environment...'
    Invoke-CheckedCommand -Executable 'uv' -Arguments @('sync', '--dev', '--locked')

    Write-Host '[2/3] Preparing WebUI...'
    if ($SkipBuild) {
        if (-not (Test-Path -LiteralPath 'web/dist/index.html')) {
            throw 'web/dist/index.html is missing. Run again without -SkipBuild.'
        }
    }
    else {
        Push-Location -LiteralPath (Join-Path $PSScriptRoot 'web')
        try {
            $dependencyStamp = 'node_modules/.webui-dependencies.sha256'
            $dependencyHash = Get-DependencyHash
            $installedHash = if (Test-Path -LiteralPath $dependencyStamp) {
                (Get-Content -LiteralPath $dependencyStamp -Raw).Trim()
            } else { '' }
            if ($installedHash -ne $dependencyHash -or
                -not (Test-Path -LiteralPath 'node_modules/.package-lock.json')) {
                Write-Host 'Frontend dependencies are missing or changed. Installing them may take a few minutes...'
                Invoke-CheckedCommand -Executable 'npm.cmd' -Arguments @('ci')
                Set-Content -LiteralPath $dependencyStamp -Value $dependencyHash -Encoding ASCII
            }
            Invoke-CheckedCommand -Executable 'npm.cmd' -Arguments @('run', 'build')
        }
        finally { Pop-Location }
    }

    if ($PrepareOnly) {
        Write-Host 'Preparation complete. No server was started.'
    }
    else {
        Write-Host "[3/3] Starting WebUI: http://127.0.0.1:$Port"
        Write-Host 'Keep this window open. Press Ctrl+C to stop the server.'
        $webArguments = @('run', '--no-sync', 'club-news', 'web', '--host', '127.0.0.1', '--port', "$Port")
        if ($NoOpen) { $webArguments += '--no-open' }
        Invoke-CheckedCommand -Executable 'uv' -Arguments $webArguments
    }
}
catch {
    Write-Host "WebUI launch failed: $($_.Exception.Message)" -ForegroundColor Red
    exit 1
}
finally { Pop-Location }
