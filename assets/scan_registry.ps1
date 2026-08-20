# Varre o registro (HKLM 64/32 + HKCU) e grava JSON sem BOM.
# Sempre usar $PSItem (o $_ some em alguns fluxos desta máquina).
param([string]$OutFile = "$PSScriptRoot\reg_export.json")

$ErrorActionPreference = 'SilentlyContinue'
$caminhos = @(
    'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\*',
    'HKLM:\SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall\*',
    'HKCU:\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\*'
)

$itens = @()
foreach ($caminho in $caminhos) {
    $props = Get-ItemProperty -Path $caminho
    foreach ($prop in $props) {
        if ($prop.DisplayName) {
            $itens += [PSCustomObject]@{
                Nome   = [string]$prop.DisplayName
                Editor = [string]$prop.Publisher
                Versao = [string]$prop.DisplayVersion
                Data   = [string]$prop.InstallDate
                Local  = [string]$prop.InstallLocation
            }
        }
    }
}

$json = ConvertTo-Json -InputObject $itens -Depth 3 -Compress
[System.IO.File]::WriteAllText($OutFile, $json, [System.Text.UTF8Encoding]::new($false))
