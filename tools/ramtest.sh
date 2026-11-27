#!/bin/sh
# shellcheck shell=sh
# Runs in the A51 rescue shell (busybox sh, RAM only); fed over nc by the host.
# Fills a tmpfs until only KEEP kB remain available (or the phone resets) and
# reports, before each step, the free pages per zone and which page frames are
# still free (/proc/kpageflags of both memory banks, gzip + base64). At the end
# every block is verified by checksum, twice. Touches no storage.
# Tunables (set on the line before this script): BIG = number of 64 MB blocks
# written first without snapshots, STEP = size of the following steps in MB,
# KEEP = MemAvailable in kB to leave (default 150000).
z() { awk '/^Node/{z=$4} /nr_free_pages /{f[z]=$2} END{printf "normal=%s dma=%s", f["Normal"], f["DMA"]}' /proc/zoneinfo; }
av() { awk '/MemAvailable/{print $2}' /proc/meminfo; }
snap() { # $1: label
	for b in 524288 8912896; do
		echo "KPF $1 $b"
		dd if=/proc/kpageflags bs=8 skip=$b count=524288 2>/dev/null | gzip -1 | base64
		echo "KPFEND"
	done
}
mkdir -p /ramtest; mount -t tmpfs -o size=3800m tmpfs /ramtest; cd /ramtest || exit 1
dd if=/dev/urandom of=big bs=1M count=64 2>/dev/null
dd if=/dev/urandom of=small bs=1M count="${STEP:-4}" 2>/dev/null
refb=$(md5sum < big); refs=$(md5sum < small)
echo "START $(z) avail=$(av) up=$(cut -d' ' -f1 /proc/uptime)"
n=0
while [ $n -lt "${BIG:-26}" ]; do n=$((n + 1)); cp big b$n; echo "BIG n=$n $(z)"; done
s=0
while [ "$(av)" -gt "${KEEP:-150000}" ]; do
	s=$((s + 1))
	echo "STEP s=$s $(z) avail=$(av) up=$(cut -d' ' -f1 /proc/uptime)"
	snap $s
	sleep 0.3
	cp small s$s
done
echo "FILLED big=$n small=$s $(z) avail=$(av)"
for pass in 1 2; do
	bad=0
	i=1; while [ $i -le $n ]; do [ "$(md5sum < b$i)" = "$refb" ] || { bad=$((bad + 1)); echo "MISMATCH b$i"; }; i=$((i + 1)); done
	i=1; while [ $i -le $s ]; do [ "$(md5sum < s$i)" = "$refs" ] || { bad=$((bad + 1)); echo "MISMATCH s$i"; }; i=$((i + 1)); done
	echo "VERIFY pass=$pass bad=$bad of $((n + s)) up=$(cut -d' ' -f1 /proc/uptime)"
	sleep 20
done
echo FINE_DONE
