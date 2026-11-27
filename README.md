# Mainline Linux 6.18 with Phosh runs natively on the Samsung Galaxy A51

Kernel patches, configuration, boot files and tools that turn a Galaxy A51
(SM-A515F, Exynos 9611, 4 GB RAM) into a native Linux phone: mainline kernel,
postmarketOS userland, Phosh, Google Chrome with GPU compositing, Wi-Fi, and
the phone as USB network storage. No Android runs underneath.

## Hardware status

| Component | Status | Notes |
|---|---|---|
| Boot | works | S-Boot -> uniLoader -> mainline kernel; system image on the userdata partition |
| RAM | works | 4 GB, uH hypervisor regions reserved ([0005](patches/0005-dts-el2-reserved.patch)) |
| CPU | works | 8 cores, cpufreq, big.LITTLE capacities ([0006](patches/0006-dts-cpu-capacity.patch)), power modes from Settings |
| Display | works | S6E3FA9 panel on the boot loader's link ([0001](patches/0001-panel-s6e3fa9.patch)), blanking by power key and idle timeout ([0002](patches/0002-panel-blank.patch)) |
| GPU | works | Mali-G72, panfrost; GPU compositing in Phosh and Chrome |
| Touch | works | Melfas MSS100, enabled at boot by [`a51-touch.start`](rootfs/etc/local.d/a51-touch.start) |
| Storage | works | UFS, F2FS userdata, 20 GB write and verify ([results](results/storage-soak.txt)) |
| USB | works | network gadget (ECM) with SSH; six 2 GB round trips with identical checksums ([results](results/storage-copytest.txt)) |
| Wi-Fi | works | SCSC mx140, WPA2/WPA3 with MFP, autoconnect at boot ([0007](patches/0007-wlbt-tx-limits.patch), [docs/wifi.md](docs/wifi.md)) |
| Battery and charging | works | SM5713 charger with temperature window ([0004](patches/0004-charger-temperature.patch)), capacity and temperature readout |
| Power key | works | screen off and on through Phosh |
| Wi-Fi reconnect | partial | first connection per boot; the rescan path after a disconnect is traced to `wlbt_net_stop()` ([docs/wifi.md](docs/wifi.md)) |
| GPU clock | partial | runs at a fixed clock; devfreq is the next step |
| Early boot | partial | boots reliably; a rare halt in MMC init recovers with VolDown + Power, and the init path is under trace |

## Building

The patches apply to the A51 kernel tree
[baoanh1123/linux-a51](https://github.com/baoanh1123/linux-a51) at commit
`1596c048` (Linux 6.18.58 with Exynos 9610/9611 and A51 support).

```sh
git clone https://github.com/baoanh1123/linux-a51 && cd linux-a51
git checkout 1596c048709041133a33b06499ea42a7cce462d8
git am ../galaxy-a51-mainline/patches/*.patch   # 0001-0007
cp ../galaxy-a51-mainline/configs/a51-phosh.config .config

# Built-in initramfs: init from this repo plus a static aarch64 busybox
mkdir a51-phosh
cp ../galaxy-a51-mainline/initramfs/a51-phosh/init ../galaxy-a51-mainline/initramfs/a51-phosh/list a51-phosh/
cp /path/to/static/busybox a51-phosh/busybox

make ARCH=arm64 CROSS_COMPILE=aarch64-none-elf- Image dtbs
make ARCH=arm64 CROSS_COMPILE=aarch64-none-elf- drivers/soc/samsung/exynos9610-wlbt.ko
```

Add [`patches/dev/0008-download-mode-on-reset.patch`](patches/dev/0008-download-mode-on-reset.patch) for development kernels.

The kernel was built with aarch64-none-elf-gcc 16.1 in an Alpine build root.
`configs/a51-test.config` together with `initramfs/a51-test` builds the
RAM-only bring-up system.

The boot image wraps the kernel in [uniLoader](https://github.com/ivoszbg/uniLoader)
with the A51 board support from
[baoanh1123/uniloader-a51](https://github.com/baoanh1123/uniloader-a51):

```sh
cp arch/arm64/boot/Image <uniloader>/blob/Image
cp arch/arm64/boot/dts/exynos/exynos9611-a51.dtb <uniloader>/blob/dtb
make -C <uniloader> ARCH=aarch64 CROSS_COMPILE=aarch64-none-elf- a51_defconfig
make -C <uniloader> ARCH=aarch64 CROSS_COMPILE=aarch64-none-elf-

# Put uniLoader into the kernel slot of an A51 boot image (header v2, e.g. the stock boot.img)
python3 tools/repack_bootimg.py boot.img <uniloader>/uniLoader boot-mainline.img
```

`repack_bootimg.py` first rebuilds the unchanged template byte for byte to
prove the parser, then swaps the kernel part and recomputes the image id.

## Flashing

Needs an unlocked boot loader and [heimdall](https://git.sr.ht/~grimler/Heimdall).
Only the BOOT partition is written.

1. Download mode: with the cable plugged in, hold VolDown + Power until the
   screen goes black, then immediately VolUp + VolDown until the warning
   screen, then VolUp once.
2. `sha256sum boot-mainline.img`, then `heimdall flash --BOOT boot-mainline.img`.
3. The system image is an ext4 file at `/data/phosh/rootfs.img` on the
   userdata partition (postmarketOS edge with Phosh). Copy the
   [`rootfs/`](rootfs) files into it, plus the Wi-Fi module to `/root/wlbt/`
   and the mx140 firmware from the stock vendor partition to
   `/lib/firmware/mx140/`.

With the development patch, every reset returns to download mode, ready for
the next flash; `heimdall print-pit` leaves it and boots the installed image.

## Notes on the port

- Silent resets under memory load came from the Samsung uH hypervisor, whose
  memory S-Boot reserves only in the DT it builds itself. The search (tmpfs
  fill test, kpageflags, the stock memory map) is in
  [docs/port-notes.md](docs/port-notes.md).
- Wi-Fi needed the firmware's TX headroom (248 bytes) and tailroom (26 bytes),
  read after the start confirmation; the measurement and the comparison with
  Samsung's driver are in [docs/wifi.md](docs/wifi.md).
- The panel stays on the link the boot loader set up, which made screen
  blanking a matter of DCS display off/on.
- Chrome runs from a Debian root through a user namespace and `pivot_root`,
  so its own sandbox stays intact ([`a51-chrome`](rootfs/usr/local/bin/a51-chrome)).
- The initramfs offers a root shell on 172.16.42.1:23 for 20 s, reachable only
  over the USB cable; the system image itself uses SSH.

## Layout

```
patches/      kernel patch series for the base tree (git am); dev/ holds the development-only patch
configs/      kernel configs: Phosh system, RAM-only bring-up
initramfs/    built-in initramfs: boot into the system image, bring-up shell
rootfs/       files for the system image: local.d start scripts, locale, printk, Chrome launcher, power modes, upgrades
tools/        boot image repacker, memory fill test, rescue capture, Wi-Fi debug, touch probe, Chrome test, rotation, USB internet sharing
docs/         port notes and Wi-Fi notes
results/      storage test logs
```

## Next

- Wi-Fi: complete a pending scan in `wlbt_net_stop()` for reconnects and close
  the interface before unregistering the wiphy for clean module unload.
- Touch: ESD alert handling inside the MSS100 driver, replacing `a51-touch.start`.
- GPU devfreq for panfrost and a look at the occasional `DATA_INVALID_FAULT`.
- Trace the early MMC init path.
- Quick hardware wins from the vendor inventory: vibration (GPIO, gpio-vibra),
  battery status and health in the fuel gauge, flashlight (SM5713), NFC (PN547).
- Larger blocks: audio (RT5665 codec and RT5510 amplifier behind the A-Box
  DSP), Bluetooth (same mx140 firmware), sensors behind the CHUB sensor hub,
  cameras, modem.
- A pmbootstrap device package, so the system image builds in one step.
