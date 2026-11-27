#!/bin/sh
# One Wi-Fi connection attempt with wpa_supplicant debug output, filtered to
# the association, the 4-way handshake and the driver log. Key material is
# kept out of the output (no -K, PSK lines removed).
# Usage (root, on the phone): sh wlan-debug.sh <unix time> <ssid> <NM profile>
set -u
WLBT_KO=${WLBT_KO:-/root/wlbt/exynos9610-wlbt.ko}
epoch=$1 ssid=$2 profile=$3
umask 077
# Take the clock from the host so the -t timestamps in the supplicant log line up with the host's time.
date -u -s @"$epoch" >/dev/null
rm -f /tmp/wpa.log
rc-service wpa_supplicant stop >/dev/null 2>&1
/sbin/wpa_supplicant -u -Dnl80211 -d -t >/tmp/wpa.log 2>&1 &
wpid=$!
sleep 3
insmod "$WLBT_KO" load_firmware=1 rx_chain=1
(cd /sys/module/exynos9610_wlbt/parameters && grep . rx_chain eapol_mlme)
for _ in $(seq 1 30); do nmcli -t -f DEVICE,STATE device | grep -q '^wlan0:disconnected' && break; sleep 1; done
for _ in $(seq 1 6); do nmcli -t -f SSID device wifi list --rescan yes 2>/dev/null | grep -qxF "$ssid" && break; sleep 5; done
nmcli -f SSID,CHAN,SIGNAL,SECURITY device wifi list --rescan no | grep -F -e SSID -e "$ssid"
sleep 8
start=$(cut -d. -f1 /proc/uptime); echo "attempt at uptime $start"
nmcli --wait 40 connection up "$profile" 2>&1 | tail -2
echo "--- state"; nmcli -t -f DEVICE,STATE device | grep wlan0; ip -4 -br addr show wlan0
echo "--- driver"
dmesg | awk -F'[][]' -v s="$start" '$2+0>s' | grep wlbt | grep -v -i -E 'fwlog|ptk|gtk' | sed -E 's/[0-9a-f]{24,}/<hex>/g; s/(([0-9a-f]{2} ){8,}[0-9a-f ]*)/<hex>/g' | head -50 | cut -c1-200
echo "--- supplicant"
wc -l < /tmp/wpa.log
grep -v -i -E 'psk|passphrase|hexdump|key data' /tmp/wpa.log | grep -E 'Trying to|Associated with|CTRL-EVENT-(CONNECTED|DISCONNECTED|SSID|ASSOC|AUTH)|State: [A-Z_0-9]+ -> (ASSOC|4WAY|GROUP|COMPLETED|DISCONNECTED|AUTHENT)|4-Way|EAPOL-Key|RX EAPOL|TX EAPOL|WPA: (RX|Send|Sending|TX|Could|Failed|Installing)|nl80211: (Connect|Disconnect|kernel reports)|failed|Failed|reason=|key_mgmt|AKM|PMF|MFP|pairwise|BIP|IGTK' | grep -v -E 'BSS: |Scan|fill_dict' | head -110 | cut -c1-190
kill "$wpid"; sleep 2
rc-service wpa_supplicant start 2>&1 | tail -1
