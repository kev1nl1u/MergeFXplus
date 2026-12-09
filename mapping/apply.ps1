# Installa una mappatura per DDJ-FLX6 + RMX-Lite, o con -Restore ripristina gli originali. Chiudi rekordbox prima!
#   .\apply.ps1                  -> RMX Lite
#   .\apply.ps1 -Profile MergeFX+ -> MergeFX+
#   .\apply.ps1 -Profile time-knob -> Time Knob
#   .\apply.ps1 -Restore         -> originali
param([switch]$Restore, [string]$Profile = "")
$dir = "$env:APPDATA\Pioneer\rekordbox6\MidiMappings"
$src = if ($Profile) { Join-Path $PSScriptRoot $Profile } else { $PSScriptRoot }
if (Get-Process rekordbox -ErrorAction SilentlyContinue) { Write-Error "Chiudi rekordbox prima."; exit 1 }
foreach ($n in "DDJ-FLX6", "RMX-Lite") {
    $dst = "$dir\$n.midi.csv"; $bak = "$PSScriptRoot\$n.midi.csv.original"
    if ($Restore) { if (Test-Path $bak) { Copy-Item $bak $dst -Force }; continue }
    if (-not (Test-Path $bak) -and (Test-Path $dst)) { Copy-Item $dst $bak }
    Copy-Item "$src\$n.midi.csv" $dst -Force
}
if ($Restore) { "Ripristinato." } else { "Mappatura '$(if ($Profile) { $Profile } else { 'rmx-lite' })' installata. Riapri rekordbox." }
