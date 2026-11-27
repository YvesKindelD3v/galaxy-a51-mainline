# Wi-Fi on the Galaxy A51 (Samsung SCSC mx140)

The A51 has Samsung's SCSC "WLBT" combo chip (Wi-Fi and Bluetooth in one
firmware, mx140) on the Exynos 9611 Maxwell interface (MIF, the name in
Samsung's SCSC code). The base tree
carries a compact mainline-style driver for it, `exynos9610-wlbt`
(`drivers/soc/samsung/wlbt-*.c`). This port brings it to a working WPA2/WPA3
connection with one fix, patch [0007](../patches/0007-wlbt-tx-limits.patch).

## Setup on the phone

- Firmware: the mx140 files from the phone's stock vendor partition, in
  `/lib/firmware/mx140/`.
- Module: built from the patched tree with
  `make ARCH=arm64 CROSS_COMPILE=... drivers/soc/samsung/exynos9610-wlbt.ko`
  and kept outside the module tree (`/root/wlbt/`).
- Boot: [`rootfs/etc/local.d/a51-wlan.start`](../rootfs/etc/local.d/a51-wlan.start)
  loads it with `load_firmware=1 rx_chain=1`. NetworkManager then connects the
  saved profile on its own.

Verified: 4-way handshake with a WPA2/WPA3 mixed access point on 5 GHz with
management frame protection (WPA-PSK + MFP), DHCP, ping, a large HTTP download
with zero rx/tx errors, and autoconnect after a reboot.

## How the fix was found

The connection attempts first ended in a firmware reset right after the
station sent its first data frame (EAPOL message 2 of the 4-way handshake).

| Step | Setting | Observation |
|---|---|---|
| 1 | defaults, 5 GHz | association succeeds, the AP drops the station after about 9 s; the network device receives nothing |
| 2 | defaults, 2.4 GHz | same as step 1 |
| 3 | `rx_chain=1`, 2.4 GHz | the AP answers the join with "try later" (0x821e) |
| 4 | `rx_chain=1`, 5 GHz | message 1 arrives, message 2 goes out as MLME_SEND_FRAME_REQ, firmware reset about 1.3 ms later |
| 5 | `rx_chain=1 eapol_mlme=0`, 5 GHz | message 2 goes out as MA_UNITDATA, firmware reset 42 µs later |

What these steps established:

- Frames from the AP arrive as MLME_RECEIVED_FRAME_IND (0x230d) in a chained
  mbulk and reach the host only with `rx_chain=1`.
- The WRONG_KEY report is a consequence of the reset; the passphrase is fine.
- The reset is the firmware raising its own reset request (a panic record at
  MIF+0x24398c), not a watchdog timeout.

A read-only comparison with Samsung's `drivers/net/wireless/scsc` showed the
mbulk layout, signal placement, pools, queue selection, doorbell order and the
FAPI layouts of MA_UNITDATA_REQ and MLME_SEND_FRAME_REQ to be equivalent. One
difference stood out:

- `wlbt_hip4_read_limits()` ran right after the host wrote START_REQ, before
  the firmware answered. The configuration version was still the host's 0 and
  the TX headroom/tailroom read as 0/0. Samsung reads them after START_CFM
  (`hip4_setup`). With zero headroom the firmware has no room in front of the
  802.3 frame for the 802.11 header.

A debugfs peek after START_CFM showed configuration version 4 and the limits
at MIF+0x35f0bc in the control block at MIF+0x35f000: `unidat_req_headroom`
248 and `unidat_req_tailroom` 26. Patch 0007 reads the limits after the start
confirmation; with it the handshake completes and data flows.

## Debugging

[`tools/wlan-debug.sh`](../tools/wlan-debug.sh) runs one connection attempt
with wpa_supplicant debug output and prints the association, the handshake and
the driver log with key material filtered out:

```sh
sudo sh wlan-debug.sh "$(date +%s)" '<ssid>' '<NetworkManager profile>'
```

## Next

- Unload: call `dev_close(w->netdev)` after `rtnl_lock()` and before
  `wiphy_lock()` in `wlbt_unregister_wiphy()`, as mac80211 does in
  `cfg80211_shutdown_all_interfaces()`; also delete `stall_timer` and cancel
  `peer_work`, `scan_rep_work` and `sae_retry_work`.
- Rescan after a disconnect: complete a pending scan in `wlbt_net_stop()`
  (wlbt-net.c), so cfg80211 clears `rdev->scan_msg` and later scans run;
  `iw dev wlan0 scan trigger` after a disconnect confirms it.
- Refused join: report a failed connect result instead of calling
  `cfg80211_disconnected()` while connecting (wlbt-mlme.c).
- Vendor order of operations: send MLME_CONNECT_RES, the packet filter and the
  ACL for RSN networks after the TX confirmation of message 4, as Samsung does
  (`connect_res_late=1` selects this path), and use a dwell time for messages
  1 to 3.
