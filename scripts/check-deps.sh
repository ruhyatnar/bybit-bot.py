#!/usr/bin/env bash
# Cek dependensi untuk macOS, Linux, dan WSL. Tidak memasang apa pun.
missing=0
check() {
  local need="$1" name="$2"; shift 2
  local out
  if out=$("$@" 2>&1); then
    printf '  OK   %-12s %s\n' "$name" "${out%%$'\n'*}"
  else
    printf '  --   %-12s belum terpasang\n' "$name"
    if [ "$need" = wajib ]; then missing=1; fi
  fi
}
echo "Wajib:"
check wajib git git --version
check wajib claude claude --version
check wajib uv uv --version
check wajib python3.13 uv python find 3.13
echo "Opsional:"
check opsional docker docker --version
check opsional compose docker compose version
check opsional tailscale tailscale version
echo "Sistem:"
echo "  $(uname -sm)"
df -h . | tail -1 | awk '{print "  disk kosong di folder ini: " $4}'
if [ "$(uname -sm)" = "Darwin x86_64" ]; then
  echo "  PERHATIAN: Mac Intel tidak punya paket siap pakai untuk semua pustaka; pakai VPS atau VM Linux."
fi
if [ "$missing" = 1 ]; then
  echo "Masih ada yang wajib dipasang; lihat docs/DEPENDENCIES.md."
  exit 1
fi
echo "Semua yang wajib sudah terpasang."
