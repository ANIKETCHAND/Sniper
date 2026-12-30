# ==============================
# Sniper Windows Uninstaller
# ==============================

$ProjectName = "sniper"
$InstallDir  = "C:\Program Files\$ProjectName"
$BinDir      = "C:\Program Files\$ProjectName\bin"

Write-Host "[*] Uninstalling $ProjectName..."

$Identity  = [Security.Principal.WindowsIdentity]::GetCurrent()
$Principal = New-Object Security.Principal.WindowsPrincipal($Identity)

if (-not $Principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    Write-Host "[!] Run PowerShell as Administrator"
    exit 1
}

# Remove from system PATH if present
$CurrentPath = [Environment]::GetEnvironmentVariable("Path", "Machine")
if ($CurrentPath -like "*$BinDir*") {
    $UpdatedPath = ($CurrentPath.Split(";") | Where-Object { $_ -and $_ -ne $BinDir }) -join ";"
    [Environment]::SetEnvironmentVariable("Path", $UpdatedPath, "Machine")
    Write-Host "[+] Removed $BinDir from system PATH"
}

if (Test-Path $InstallDir) {
    Remove-Item -Recurse -Force $InstallDir
    Write-Host "[+] Removed $InstallDir"
} else {
    Write-Host "[!] Not installed"
}
