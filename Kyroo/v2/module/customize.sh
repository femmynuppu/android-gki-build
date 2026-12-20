#!/system/bin/sh
# shellcheck shell=sh disable=SC2034,SC2154
[ "${KSU:-}" = true ] || abort "Pasang melalui KernelSU Manager."
[ "$(getprop ro.product.device)" = aristotle ] || abort "Khusus Xiaomi 13T (aristotle)."
[ "$(getprop ro.product.cpu.abi)" = arm64-v8a ] || abort "Butuh Android arm64."
[ "$API" -ge 33 ] || abort "Butuh Android 13 atau lebih baru."
[ -x /data/adb/ksu/bin/busybox ] || abort "BusyBox KernelSU tidak tersedia."
for part in kyroo.sh boot-completed.sh uninstall.sh lib/config.sh lib/control.sh lib/memory.sh \
    lib/monitor.sh lib/perf.sh lib/sample.sh lib/render.sh lib/generate.sh lib/options.sh \
    bin/kyroo-metrics webroot/app.js webroot/style.css webroot/index.html; do
    [ -f "$MODPATH/$part" ] && [ ! -L "$MODPATH/$part" ] && [ -s "$MODPATH/$part" ] ||
        abort "Berkas tidak lengkap. Periksa ZIP KYRO."
    case "$part" in *.sh) /data/adb/ksu/bin/busybox sh -n "$MODPATH/$part" || abort "Skrip tidak valid." ;; esac
done
[ ! -L /data/adb/kyroo_13t ] || abort "Lokasi data KYRO tidak valid."
set_perm "$MODPATH/bin/kyroo-metrics" 0 0 0750
for script in "$MODPATH"/*.sh "$MODPATH"/lib/*.sh; do
    set_perm "$script" 0 0 0750
done
ui_print "KYRO 13T · Buka WebUI setelah boot."
ui_print "Cek konflik modul sebelum mengubah profil. ZRAM memerlukan konfirmasi."
