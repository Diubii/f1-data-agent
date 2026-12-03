# Starts the agent backend (FastAPI on :8000) and the dashboard (Vite on :5173) together, on Windows.
# Ctrl+C stops both. Usage, from the repo root in PowerShell: .\dev.ps1
# If scripts are blocked: powershell -ExecutionPolicy Bypass -File .\dev.ps1
$ErrorActionPreference = "Stop"

$Root = $PSScriptRoot
$AgentPort = if ($env:AGENT_PORT) { $env:AGENT_PORT } else { "8000" }
$Uvicorn = Join-Path $Root "agent\.venv\Scripts\uvicorn.exe"

if (-not (Test-Path $Uvicorn)) {
    Write-Error "Missing agent\.venv: cd agent; py -m venv .venv; .venv\Scripts\pip install -r requirements.txt"
    exit 1
}
if (-not (Get-Command bun -ErrorAction SilentlyContinue)) {
    Write-Error "Bun not found: install it from https://bun.sh"
    exit 1
}
if (-not (Test-Path (Join-Path $Root "web\node_modules"))) {
    Write-Host "Installing web dependencies..."
    Push-Location (Join-Path $Root "web"); bun install; Pop-Location
}
if (-not (Test-Path (Join-Path $Root ".env"))) {
    Write-Warning "No .env at the repo root, the dashboard will use the mock agent (copy .env.example .env)."
}

# Both services write to this console; their logs interleave.
$agent = Start-Process -FilePath $Uvicorn -ArgumentList "f1agent.server:app", "--port", $AgentPort, "--reload" `
    -WorkingDirectory (Join-Path $Root "agent") -NoNewWindow -PassThru
$web = Start-Process -FilePath "bun" -ArgumentList "run", "dev" `
    -WorkingDirectory (Join-Path $Root "web") -NoNewWindow -PassThru

try {
    # Stop everything as soon as one of the two exits (e.g. port already in use).
    while (-not $agent.HasExited -and -not $web.HasExited) { Start-Sleep -Milliseconds 500 }
}
finally {
    # taskkill /T stops the whole tree: uvicorn's reloader and worker, bun and Vite.
    foreach ($p in @($agent, $web)) {
        if (-not $p.HasExited) { taskkill /PID $p.Id /T /F | Out-Null }
    }
    Write-Host "Stopped agent and web."
}
