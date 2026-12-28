# Cek dependensi untuk Windows PowerShell. Tidak memasang apa pun.
$script:missing = $false
function Check($need, $name, $exe, $arguments) {
  $out = $null
  if (Get-Command $exe -ErrorAction SilentlyContinue) {
    $out = & $exe @arguments 2>$null | Select-Object -First 1
    if ($LASTEXITCODE -ne 0) { $out = $null }
  }
  if ($out) { "  OK   {0,-12} {1}" -f $name, $out }
  else {
    "  --   {0,-12} belum terpasang" -f $name
    if ($need -eq "wajib") { $script:missing = $true }
  }
}
"Wajib:"
Check "wajib" "git" "git" @("--version")
Check "wajib" "claude" "claude" @("--version")
Check "wajib" "uv" "uv" @("--version")
Check "wajib" "python3.13" "uv" @("python", "find", "3.13")
"Opsional:"
Check "opsional" "docker" "docker" @("--version")
Check "opsional" "wsl" "wsl" @("--status")
"Sistem:"
"  RAM (GB): {0:N0}" -f ((Get-CimInstance Win32_ComputerSystem).TotalPhysicalMemory / 1GB)
if ($script:missing) { "Masih ada yang wajib dipasang; lihat docs/DEPENDENCIES.md."; exit 1 }
"Semua yang wajib sudah terpasang."
