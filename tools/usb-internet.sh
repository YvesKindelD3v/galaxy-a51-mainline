#!/bin/sh
# Share the host's internet connection with the A51 over USB (run on the Linux host).
# Usage: sudo sh usb-internet.sh [on|off]
# Forwarding and the NAT table last until the host reboots (run "on" again);
# the ufw route rule stays until "off". "off" restores the forwarding setting
# that was in place before "on".
set -e
# Host side of the USB network: the interface name follows from the fixed
# host MAC address in initramfs/a51-phosh/init (02:a5:10:00:00:02).
usb=${A51_USB_IF:-enx02a510000002}
phone=172.16.42.1
wan=$(ip -4 route show default | awk '{print $5; exit}')
state=/run/a51-ip-forward

case "${1:-on}" in
on)
	[ -n "$wan" ] || { echo "no default route"; exit 1; }
	[ -e "$state" ] || sysctl -n net.ipv4.ip_forward > "$state"
	sysctl -qw net.ipv4.ip_forward=1
	nft -f - <<NFT
table ip a51nat
delete table ip a51nat
table ip a51nat {
	chain post {
		type nat hook postrouting priority srcnat;
		ip saddr $phone oifname "$wan" masquerade
	}
}
NFT
	ufw route allow in on "$usb" out on "$wan" from "$phone"
	echo "on: $phone -> $wan"
	;;
off)
	nft delete table ip a51nat 2>/dev/null || true
	ufw route delete allow in on "$usb" out on "$wan" from "$phone"
	if [ -e "$state" ]; then
		sysctl -qw net.ipv4.ip_forward="$(cat "$state")"
		rm -f "$state"
	fi
	echo off
	;;
*)
	echo "usage: $0 [on|off]"; exit 1
	;;
esac
