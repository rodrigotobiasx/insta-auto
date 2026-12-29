# Roda a cada 30 min (Agendador de Tarefas). Atualiza o programa e publica o que estiver pronto.
$dir = Split-Path -Parent $MyInvocation.MyCommand.Path
$cfg = Get-Content -Raw (Join-Path $dir "config.json") | ConvertFrom-Json
try {
    Invoke-WebRequest -UseBasicParsing "https://raw.githubusercontent.com/$($cfg.repo)/main/local/publicar_local.py" `
        -OutFile (Join-Path $dir "publicar_local.novo") -TimeoutSec 60
    Move-Item -Force (Join-Path $dir "publicar_local.novo") (Join-Path $dir "publicar_local.py")
} catch {}
$py = (Get-Content (Join-Path $dir "python.txt") -ErrorAction SilentlyContinue)
if (-not $py) { $py = "py" }
Set-Location $dir
& $py publicar_local.py *>> (Join-Path $dir "saida.txt")
