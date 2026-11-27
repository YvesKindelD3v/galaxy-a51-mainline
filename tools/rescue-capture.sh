#!/bin/sh
# Catch the 20 s rescue shell of initramfs/a51-phosh/init (port 23 on the USB
# network), keep the phone in the RAM-only initramfs and save pstore,
# power-supply samples and dmesg. Read-only on the phone: mounts nothing but
# pstore and touches only /tmp/stay.
# Usage: rescue-capture.sh   (start it on the host, then reboot the phone)
# The single-quoted commands run on the phone, so they must not expand here.
# shellcheck disable=SC2016
phone=172.16.42.1
out="$(dirname "$0")/rescue-$(date +%H%M)"
mkdir -p "$out"
echo "waiting for $phone:23 ..."
end=$(($(date +%s) + 300))
until nc -z -w 1 "$phone" 23 2>/dev/null; do
	[ "$(date +%s)" -lt "$end" ] || { echo "no rescue shell within 5 min"; exit 1; }
	sleep 0.3
done
date +"%T rescue shell reachable"
{
	echo 'touch /tmp/stay && echo STAY_OK'
	sleep 1
	echo 'mkdir -p /sys/fs/pstore; mount -t pstore pstore /sys/fs/pstore; ls -la /sys/fs/pstore'
	echo 'for f in /sys/fs/pstore/*; do echo "=== FILE $f"; cat "$f"; done'
	echo 'i=0; while [ $i -lt 6 ]; do echo "=== POWER $(cut -d" " -f1 /proc/uptime)"; cat /sys/class/power_supply/*/uevent; i=$((i + 1)); sleep 5; done'
	echo 'echo "=== DMESG"; dmesg; echo END_OF_DUMP'
	sleep 45
} | nc -w 60 "$phone" 23 > "$out/dump.txt" 2>&1
date +"%T dump finished"
ls -la "$out"; grep -c . "$out/dump.txt"; grep -E 'STAY_OK|END_OF_DUMP' "$out/dump.txt"
