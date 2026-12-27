Param(
    [string]$Host = "127.0.0.1",
    [int]$Port = 8000,
    [switch]$Reload
)

Write-Host "Starting QVM API at http://$Host:$Port ..."
$env:PYTHONPATH = "src"
$args = @("-m", "uvicorn", "api.app:app", "--host", $Host, "--port", "$Port")
if ($Reload) { $args += "--reload" }

python @args
