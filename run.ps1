# ============================================================================
#  SuperAgente 2 — sobe o conselho no Windows
#
#  Uso normal:      .\run.ps1
#  Outra porta:     .\run.ps1 -Port 8200
#  Sem chaves:      .\run.ps1 -Demo        (roda o modo simulado)
#  Acessar do celular/Tailscale:  .\run.ps1 -Rede
#  Exigir senha:    .\run.ps1 -Senha       (login ligado)
#
#  Padrão: SEM senha (é a sua máquina, 127.0.0.1).
#
#  Se o PowerShell reclamar de política de execução:
#    Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
# ============================================================================
param(
  [int]$Port = 8100,
  [switch]$Rede,
  [switch]$Demo,
  [switch]$Senha
)

$ErrorActionPreference = "Stop"
Set-Location -Path $PSScriptRoot

Write-Host ""
Write-Host "  SUPERAGENTE 2 " -ForegroundColor Cyan -NoNewline
Write-Host "· mente comum" -ForegroundColor DarkGray

# ---------- python ----------
$py = $null
foreach ($cand in @("python", "py")) {
  try {
    $null = & $cand --version 2>$null
    if ($LASTEXITCODE -eq 0) { $py = $cand; break }
  } catch { }
}
if (-not $py) {
  Write-Host "  X Python não encontrado. Instale em https://python.org (marque 'Add to PATH')." -ForegroundColor Red
  exit 1
}
$ver = & $py --version 2>&1
Write-Host "  → $ver" -ForegroundColor DarkGray

# ---------- dependências ----------
$ok = $false
try { & $py -c "import fastapi, uvicorn, httpx" 2>$null; $ok = ($LASTEXITCODE -eq 0) } catch { $ok = $false }
if (-not $ok) {
  Write-Host "  → instalando dependências (só na primeira vez)…" -ForegroundColor Yellow
  & $py -m pip install --quiet --upgrade pip
  & $py -m pip install --quiet -r requirements.txt
}

# ---------- ambiente ----------
$env:SA_PORT = "$Port"
if ($Rede) { $env:SA_HOST = "0.0.0.0" } else { $env:SA_HOST = "127.0.0.1" }
if ($Demo) { $env:SA_DEMO = "on" }
if ($Senha) { $env:SA_AUTH = "on" }   # sem -Senha, vale o .env (padrão: off)
if (-not $env:SA_DATA_DIR) { $env:SA_DATA_DIR = Join-Path $PSScriptRoot "data" }

# ---------- endereços ----------
Write-Host ""
Write-Host "  Painel:   " -ForegroundColor DarkGray -NoNewline
Write-Host "http://localhost:$Port" -ForegroundColor Green
if ($Rede) {
  $ips = Get-NetIPAddress -AddressFamily IPv4 |
         Where-Object { $_.IPAddress -notlike "127.*" -and $_.IPAddress -notlike "169.254.*" } |
         Select-Object -ExpandProperty IPAddress
  foreach ($ip in $ips) {
    Write-Host "  Na rede:  " -ForegroundColor DarkGray -NoNewline
    Write-Host "http://${ip}:$Port" -ForegroundColor Green
  }
  Write-Host "  (só use -Rede em rede privada: Tailscale, Wi-Fi de casa)" -ForegroundColor DarkYellow
}
if ($Demo) { Write-Host "  Modo DEMO ligado: respostas simuladas, nenhuma chave usada." -ForegroundColor Yellow }
if ($Rede -and -not $Senha) {
  Write-Host "  ATENCAO: painel aberto na rede e SEM senha. Use -Senha quando for -Rede." -ForegroundColor DarkYellow
}
Write-Host "  Ctrl+C para parar." -ForegroundColor DarkGray
Write-Host ""

& $py -m uvicorn superagente.mente.api:app --host $env:SA_HOST --port $Port
