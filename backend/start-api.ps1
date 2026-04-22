# Stops anything listening on port 8000, then starts the API (avoids WinError 10048).
$port = 8000
$conns = Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue
foreach ($c in $conns) {
    Write-Host "Stopping PID $($c.OwningProcess) on port $port..."
    Stop-Process -Id $c.OwningProcess -Force -ErrorAction SilentlyContinue
}
Set-Location $PSScriptRoot
# 0.0.0.0: reachable from browser and from other hosts (e.g. WSL) via your LAN IP if needed
python -m uvicorn app.main:app --host 0.0.0.0 --port $port
