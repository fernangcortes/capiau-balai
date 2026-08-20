# Cria o atalho "CapIAu Balai" no Desktop apontando para o exe empacotado.
$ErrorActionPreference = 'Stop'
$exe = 'C:\Users\FGC\dev\capiau\balai\dist\CapIAuBalai\CapIAuBalai.exe'
if (-not (Test-Path $exe)) { throw "exe nao encontrado: $exe" }
$ws = New-Object -ComObject WScript.Shell
$lnk = $ws.CreateShortcut("$env:USERPROFILE\Desktop\CapIAu Balai.lnk")
$lnk.TargetPath = $exe
$lnk.WorkingDirectory = Split-Path $exe
$lnk.Description = 'Inventario inteligente de apps (busca semantica, grafo, pacotes)'
$lnk.Save()
Write-Output "atalho criado"
