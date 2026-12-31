# Instala o publicador local do BitBrowser (Windows).
# Uso (PowerShell):  powershell -ExecutionPolicy Bypass -File instalar.ps1 -Perfil "nome do perfil no BitBrowser"
param(
    [string]$Perfil = "",
    [string]$Repo = "rodrigotobiasx/insta-auto"
)
$ErrorActionPreference = "Continue"
$dir = Join-Path $env:USERPROFILE "insta-auto-local"
New-Item -ItemType Directory -Force -Path $dir | Out-Null
$raw = "https://raw.githubusercontent.com/$Repo/main/local"

Write-Host "1/4 Baixando o programa..."
foreach ($f in @("publicar_local.py", "executar.ps1", "oculto.vbs")) {
    Invoke-WebRequest -UseBasicParsing "$raw/$f" -OutFile (Join-Path $dir $f)
}

Write-Host "2/4 Conferindo o Python..."
$py = $null
foreach ($c in @("py", "python")) {
    try { cmd /c "$c --version >nul 2>&1"; if ($LASTEXITCODE -eq 0) { $py = $c; break } } catch {}
}
if (-not $py) {
    Write-Host "Instalando o Python 3.12 (winget)..."
    winget install -e --id Python.Python.3.12 --silent --accept-package-agreements --accept-source-agreements
    $env:Path = [System.Environment]::GetEnvironmentVariable("Path", "Machine") + ";" + [System.Environment]::GetEnvironmentVariable("Path", "User")
    $py = "py"
}
Set-Content -Path (Join-Path $dir "python.txt") -Value $py

Write-Host "3/4 Instalando bibliotecas..."
cmd /c "$py -m pip install --upgrade --quiet --disable-pip-version-check requests playwright 2>&1"
if ($LASTEXITCODE -ne 0) { Write-Host "ERRO ao instalar as bibliotecas (codigo $LASTEXITCODE)"; exit 1 }
cmd /c "$py -c ""import requests, playwright; print('bibliotecas OK')"" 2>&1"

$cfg = Join-Path $dir "config.json"
if (-not (Test-Path $cfg)) {
    $obj = [ordered]@{
        repo = $Repo; ramo = "main"
        contas = [ordered]@{ bibliaclara = $Perfil }
        bitbrowser_api = "http://127.0.0.1:54345"
        intervalo_minimo_horas = 6
        telegram_bot_token = ""; telegram_chat_id = ""
    }
    $obj | ConvertTo-Json -Depth 4 | Set-Content -Encoding UTF8 $cfg
}

Write-Host "4/4 Agendando de hora em hora, sem janela (so abre o BitBrowser nos horarios do janelas.json)..."
$acao = New-ScheduledTaskAction -Execute "wscript.exe" -Argument "`"$dir\oculto.vbs`""
$horas = 0..23 | ForEach-Object { New-ScheduledTaskTrigger -Daily -At "$($_):00" }
Register-ScheduledTask -TaskName "InstaAuto Publicador" -Action $acao -Trigger $horas -Settings (New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries) -Force | Out-Null

Write-Host ""
Write-Host "Pronto. Pasta: $dir"
Write-Host "Perfis do BitBrowser encontrados:"
cmd /c "$py ""$(Join-Path $dir "publicar_local.py")"" --perfis 2>&1"
