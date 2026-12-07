# Put the laptop's "ubuntu" firmware boot entry first (for the unattended x86 rounds), or put
# Windows Boot Manager back first afterwards. Run in PowerShell as administrator:
#   powershell -ExecutionPolicy Bypass -File setup\x86-bootorder.ps1            # ubuntu first
#   powershell -ExecutionPolicy Bypass -File setup\x86-bootorder.ps1 -Restore   # Windows first
# Only the firmware BootOrder changes (bcdedit {fwbootmgr} displayorder); no entry is created or
# deleted. If this firmware refuses the write (it refused Linux's write to Boot0001 on
# 2026-11-21), use the BIOS instead: F2 at power-on -> Boot -> Boot Option #1.
param([switch]$Restore)
$ErrorActionPreference = 'Stop'
$admin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
if (-not $admin) { Write-Host 'Run this in PowerShell opened as administrator.'; exit 1 }

Write-Host '--- before:'; bcdedit /enum '{fwbootmgr}'
if ($Restore) {
  $target = '{bootmgr}'
} else {
  # Firmware entries come as blocks: "identifier {guid}" ... "description ubuntu".
  $id = $null; $target = $null
  foreach ($line in (bcdedit /enum firmware)) {
    if ($line -match '^identifier\s+(\{[0-9a-fA-F-]+\})') { $id = $Matches[1] }
    elseif ($line -match '^description\s+ubuntu\s*$' -and $id) { $target = $id; break }
  }
  if (-not $target) { Write-Host 'No firmware entry named "ubuntu" found. Nothing changed.'; exit 1 }
}
bcdedit /set '{fwbootmgr}' displayorder $target /addfirst
if ($LASTEXITCODE -ne 0) { Write-Host 'The firmware refused the change. Use the BIOS (F2 -> Boot) instead.'; exit 1 }
Write-Host '--- after:'; bcdedit /enum '{fwbootmgr}'
Write-Host ('OK: first boot entry is now ' + $target)
