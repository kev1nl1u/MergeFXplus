# Installs a DDJ-FLX6 + RMX-Lite mapping, or restores the originals with -Restore. Close rekordbox first!
#   .\apply.ps1                  -> RMX Lite
#   .\apply.ps1 -Profile MergeFX+ -> MergeFX+
#   .\apply.ps1 -Profile time-knob -> Time Knob
#   .\apply.ps1 -Restore         -> originals
param([switch]$Restore, [string]$Profile = "")
$dir = "$env:APPDATA\Pioneer\rekordbox6\MidiMappings"
$src = if ($Profile) { Join-Path $PSScriptRoot $Profile } else { $PSScriptRoot }
if (Get-Process rekordbox -ErrorAction SilentlyContinue) { Write-Error "Close rekordbox first."; exit 1 }
foreach ($n in "DDJ-FLX6", "RMX-Lite") {
    $dst = "$dir\$n.midi.csv"; $bak = "$PSScriptRoot\$n.midi.csv.original"
    if ($Restore) { if (Test-Path $bak) { Copy-Item $bak $dst -Force }; continue }
    if (-not (Test-Path $bak) -and (Test-Path $dst)) { Copy-Item $dst $bak }
    Copy-Item "$src\$n.midi.csv" $dst -Force
}
if ($Restore) { "Restored." } else { "Mapping '$(if ($Profile) { $Profile } else { 'rmx-lite' })' installed. Reopen rekordbox." }
