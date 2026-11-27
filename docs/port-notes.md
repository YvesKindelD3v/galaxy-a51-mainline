# Port notes

Engineering notes from bringing mainline Linux 6.18 with Phosh up on a Galaxy
A51 (SM-A515F, 4 GB RAM, Exynos 9611). They explain the patches and the
rootfs files and record how the hard problems were located.

## Boot chain

```
S-Boot (stock, unlocked) -> BOOT partition: Android boot image v2
                               kernel part = uniLoader + Image + DTB
                            -> Linux 6.18.58 with built-in initramfs
                            -> /data/phosh/rootfs.img
                               (ext4 loop image on F2FS userdata)
                            -> OpenRC, Phosh
```

- S-Boot loads the kernel part of the boot image. uniLoader sits there, sets
  up the display controller for a simple framebuffer and jumps to the
  embedded mainline Image with the static DTB from the patched tree.
- The kernel carries a small busybox initramfs
  ([`initramfs/a51-phosh`](../initramfs/a51-phosh)). It brings up USB
  networking (ECM gadget, postmarketOS addresses), offers a root shell on port
  23 for 20 s (rescue access, reachable only over the USB cable link), then
  mounts the userdata partition and switches into the system image.
  `touch /tmp/stay` from the shell keeps the phone in RAM for inspection.
- The system is a postmarketOS edge userland with Phosh. It has no kernel
  package: `/boot` stays empty and `/etc/deviceinfo` only carries the
  architecture and the zram algorithm, so package upgrades leave BOOT alone.
- [`initramfs/a51-test`](../initramfs/a51-test) is the bring-up variant: RAM
  only, rescue shell over the USB cable link, battery and DRM status every
  30 s in the kernel log.

## Silent resets under memory load: the uH hypervisor

Symptom: the phone reset without any kernel message under load: Chrome, a
large `apk add`, `dd`, opening a second browser tab. Capping the CPU clock
changed nothing.

How it was located:

1. The reset reproduced in the RAM-only rescue shell, without storage, GPU
   userspace or Phosh: filling a tmpfs reset the phone at about 2.0 GB used.
   Battery and 60 s of all-core CPU load were fine.
2. [`tools/ramtest.sh`](../tools/ramtest.sh) fills tmpfs in 4 MB steps and
   records, before each step, which page frames are still free
   (`/proc/kpageflags` of both DRAM banks). The reset came when allocation in
   the low bank passed about 0x86e00000.
3. Samsung's vendor source places the uH hypervisor log at 0x87100000. The
   memory map of a stock-booted kernel (read from the old postmarketOS boot
   image) showed what S-Boot adds to the DT it hands over: `el2_code` at
   0x87000000 + 2 MiB and `el2_earlymem` at 0x8fe600000 + 26 MiB. uniLoader
   boots the static DT instead, so Linux used that memory as normal RAM.
4. With `el2-code` reserved the fill test ran to 3.46 GB with intact
   checksums. `el2-earlymem` is reserved as well: kpageflags showed the
   kernel's own memblock data in that region.

Patch [0005](../patches/0005-dts-el2-reserved.patch) adds both regions as
`no-map` reserved memory. Patch
[0003](../patches/0003-dts-4gb-memory.patch) describes the 4 GB memory layout
of this variant (the boot loader's map ends at 0x8ffffffff).

Also checked on the way: the vendor reserved regions for modem, A-Box, CP
log, GNSS and CHUB (238 MiB) were reserved in a test DTB; the reset stayed,
so they were not the cause and are not part of the series.

## Display: S6E3FA9 panel on the inherited link

- The A51 used here reports `lcdtype` 0x800042. The vendor kernel picks the
  EA8076 panel only if `(lcdtype & 0xc0) == 0x80`; this one is Samsung's
  S6E3FA9. Patch [0001](../patches/0001-panel-s6e3fa9.patch) switches the init
  sequence to the common S6E3FA9 settings and adds `ea8076.inherit` (default
  on): the driver keeps the panel as the boot loader left it, without reset,
  rails or init sequence.
- Screen blanking: in command mode the panel keeps showing its last frame from
  its own memory once the display controller stops. Patch
  [0002](../patches/0002-panel-blank.patch) sends DCS display off/on on the
  inherited link, so the power key and the idle timeout turn the panel dark
  and back on (kernel log: DECON stopped/running).
- `exynos9610-dpu ... swiotlb buffer is full` in the log comes from wlroots
  trying direct scanout of panfrost buffers: the DPU uses the DMA GEM helper
  with a 32-bit mask and needs contiguous memory below 4 GB, so the import
  fails and wlroots composites instead. drm_prime maps with
  `DMA_ATTR_SKIP_CPU_SYNC`, so no bounce copy happens.

## GPU

Mali-G72 with panfrost and Mesa; Chrome runs with GPU compositing. The GPU
runs at a fixed 1053 MHz without devfreq.

## Touch

The Melfas MSS100 raises an alert at power-up and keeps its display sync
(page 6, offset 0x34) on; until both are handled it reports no touches.
[`rootfs/etc/local.d/a51-touch.start`](../rootfs/etc/local.d/a51-touch.start)
consumes the alert and turns the sync off over I2C at boot.
[`tools/touch_probe.py`](../tools/touch_probe.py) shows the controller's
event info bytes and alerts next to the running driver.

## CPU

Eight cores, cpufreq over the full range. Without `capacity-dmips-mhz` the
scheduler treated all cores as equal. Patch
[0006](../patches/0006-dts-cpu-capacity.patch) uses the values mainline has
for the same Cortex-A53/A73 pair in `hi3660.dtsi`; the kernel then reports
`cpu_capacity` 445 for the A53 cores and 1024 for the A73 cores.

Power modes: power-profiles-daemon has no platform driver here.
[`a51-power-watch`](../rootfs/usr/local/bin/a51-power-watch) follows its
active profile over D-Bus and sets `scaling_max_freq`: "power-saver" caps each
cluster at the middle step of its frequency table, "balanced" restores the
full range. Settings > Power switches it from the UI.

## Charging

Patch [0004](../patches/0004-charger-temperature.patch) stops charging
outside the battery temperature window of Samsung's A51 tree (0 to 50 degC,
resume at 2 and 48 degC) and keeps the SM5713 charger watchdog armed across
suspend.

## Download mode on reset

The development patch
[0008](../patches/dev/0008-download-mode-on-reset.patch) writes the
download-mode request to the PMU INFORM3 register early in boot. Every reset,
including a crash or a hang ended by the keys, lands in download mode, where
heimdall can flash the next image. `heimdall print-pit` leaves download mode
and boots the installed image. Drop the patch for a kernel that should
reboot normally.

## Userland

- Locale: [`10-a51-locale.sh`](../rootfs/etc/profile.d/10-a51-locale.sh) sets
  a German UI; the German keyboard layout comes from a dconf default.
- Kernel log to pstore:
  [`90-a51-printk.conf`](../rootfs/etc/sysctl.d/90-a51-printk.conf) raises the
  console log level, because OpenRC's `dmesg_level=1` otherwise silences the
  ramoops console after `switch_root`.
- On-screen keyboard: gnome-session does not start phosh-osk-stevia here;
  [`a51-osk-watch`](../rootfs/usr/local/bin/a51-osk-watch) starts it when the
  session runs without it.
- Google Chrome: Chrome has no musl build, so it lives in a Debian root on
  `/data`. [`a51-chrome`](../rootfs/usr/local/bin/a51-chrome) enters it
  unprivileged with a user namespace and `pivot_root` (not `chroot`), which
  keeps Chrome's own sandbox working, and starts it natively on Wayland.
- Window size: phoc `scale-to-fit` makes desktop-sized windows fit the
  360 x 800 logical screen.
- Updates: [`a51-upgrade`](../rootfs/etc/periodic/daily/a51-upgrade) runs
  every night from crond and upgrades both the Alpine packages and the
  Debian root.

## Storage and USB

- Home lives on the userdata partition (bind mount), with about 100 GB free.
- USB networking plus SSH turn the phone into network storage for a host:
  [`results/storage-copytest.txt`](../results/storage-copytest.txt) (six 2 GB
  round trips, all checksums identical) and
  [`results/storage-soak.txt`](../results/storage-soak.txt) (20 GB written in
  111 s and verified).
- [`tools/usb-internet.sh`](../tools/usb-internet.sh) shares the host's
  internet connection over the USB link (nftables masquerade plus a ufw route
  rule).

## Debugging toolkit

- [`tools/rescue-capture.sh`](../tools/rescue-capture.sh): catches the 20 s
  rescue shell after a reboot, keeps the phone in RAM and saves pstore,
  power-supply samples and dmesg.
- pstore: after a reset, mount pstore on `/sys/fs/pstore` right away and read
  `console-ramoops-0`.
- [`tools/ramtest.sh`](../tools/ramtest.sh): the memory fill test above.
- [`tools/chrome_smoke_test.py`](../tools/chrome_smoke_test.py): drives Chrome
  over the DevTools protocol (tabs, touch scrolling, tab switches, typing) and
  logs each step with the uptime.
- [`tools/rotate.py`](../tools/rotate.py): rotates the screen through Mutter's
  DisplayConfig API from an SSH shell.

## Next

- Display: reject foreign dma-bufs in the DPU's `gem_prime_import`, so wlroots
  composites without the failed scanout attempt and the swiotlb message.
- Touch: handle ESD alerts inside the MSS100 driver (power cycle, as the
  vendor driver does), replacing `a51-touch.start`.
