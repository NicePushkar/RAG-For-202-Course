$ErrorActionPreference = 'Stop'
$python = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
Set-Location $PSScriptRoot
if (!(Test-Path .env)) { throw 'Create .env using .env.example first.' }

function Test-CopilotService([int]$Port, [string]$Path) {
    $listeners = [System.Net.NetworkInformation.IPGlobalProperties]::GetIPGlobalProperties().GetActiveTcpListeners()
    if ($Port -notin $listeners.Port) { return $false }
    $base = "http://127.0.0.1:$Port"
    try {
        $health = Invoke-RestMethod "$base$Path" -TimeoutSec 4
        if ($Port -eq 8000) {
            $schema = Invoke-RestMethod "$base/openapi.json" -TimeoutSec 4
            if ($health.ok -and $schema.paths.'/api/v1/chat'.post -and $schema.paths.'/api/v1/reviews'.get) { return $true }
        } elseif ($health -eq 'ok') { return $true }
    } catch {
        # The port may belong to another application or a server still starting.
    }
    throw "Port $Port is busy but the expected service did not respond. Wait for startup or check the listener with netstat -ano."
}

$apiRunning = Test-CopilotService 8000 '/api/v1/health'
$demoRunning = Test-CopilotService 8501 '/_stcore/health'
try { Invoke-RestMethod http://127.0.0.1:6333/readyz -TimeoutSec 3 | Out-Null }
catch {
    docker start northwind-qdrant
    if ($LASTEXITCODE -ne 0) {
        docker run -d --name northwind-qdrant -p 127.0.0.1:6333:6333 -v northwind_vectors:/qdrant/storage qdrant/qdrant:v1.14.1
    }
    Start-Sleep -Seconds 4
}
if (Test-Path "$HOME\.cache\huggingface\hub\models--BAAI--bge-base-en-v1.5\snapshots") { $env:HF_HUB_OFFLINE='1' }
if (!$demoRunning) {
    Start-Process -FilePath $python -ArgumentList '-m streamlit run frontend/demo.py --server.address 127.0.0.1 --server.port 8501 --server.headless true' -WindowStyle Hidden
}
Write-Host 'Streamlit: http://127.0.0.1:8501'
if ($apiRunning) {
    Write-Host 'Copilot already running at http://127.0.0.1:8000'
    return
}
& $python -m uvicorn backend.api:app --host 127.0.0.1 --port 8000 --no-access-log
