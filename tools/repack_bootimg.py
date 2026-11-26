#!/usr/bin/env python3
"""Replace the kernel of an Android boot image (header version 2).

The parser is checked first: the unchanged input is rebuilt and must match
byte for byte, except for the SHA-1 id in the header. Then the kernel part is
replaced (here: the uniLoader binary that carries the mainline Image and DTB),
the id is recomputed and the new image is written.

Usage: repack_bootimg.py <template boot.img> <new kernel> <out.img>
"""

import argparse
import hashlib
import struct
import sys

MAGIC = b"ANDROID!"
ID_START, ID_END = 576, 608  # Header field "id" (SHA-1, zero padded to 32 bytes)
V1_V2_OFFSET = (
    1632  # Start of the v1/v2 fields: recovery_dtbo_size, offset, header_size, dtb_size, dtb_addr
)


def split(image):
    """Return (page size, list of parts, bytes used) of a header v2 image."""
    ks, _ka, rs, _ra, ss, _sa, _tags, page, ver = struct.unpack_from("<9I", image, 8)
    if image[:8] != MAGIC or ver != 2:
        raise ValueError("not an Android boot image with header version 2")
    dtbo_s, _dtbo_off, _hsize, dtb_s, _dtb_a = struct.unpack_from("<IQIIQ", image, V1_V2_OFFSET)
    if dtbo_s:
        raise ValueError(
            f"the template carries a recovery DTBO ({dtbo_s} bytes); "
            "only boot images without one are supported"
        )
    off, parts = page, []
    for size in (ks, rs, ss, dtbo_s, dtb_s):
        parts.append(image[off : off + size])
        off += (size + page - 1) // page * page
    if off > len(image):
        raise ValueError(
            f"the image is truncated: the header describes {off} bytes, the file has {len(image)}"
        )
    return page, parts, off


def build(header, page, parts):
    """Assemble an image from a header template and its parts."""
    h = bytearray(header[:page])
    sha = hashlib.sha1()
    for p in parts:
        sha.update(p)
        sha.update(struct.pack("<I", len(p)))
    struct.pack_into("<I", h, 8, len(parts[0]))
    h[ID_START:ID_END] = sha.digest().ljust(ID_END - ID_START, b"\0")
    return bytes(h) + b"".join(p + b"\0" * (-len(p) % page) for p in parts)


def main(argv=None):
    """Replace the kernel part of the template image and write the result."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("template", help="boot image whose header and other parts are kept")
    parser.add_argument("kernel", help="new kernel part")
    parser.add_argument("out", help="output image")
    args = parser.parse_args(argv)

    with open(args.template, "rb") as f:
        image = f.read()
    try:
        page, parts, used = split(image)
    except ValueError as e:
        sys.exit(f"{args.template}: {e}")
    names = ("kernel", "ramdisk", "second", "dtbo", "dtb")
    sizes = " ".join(f"{n}={len(p)}" for n, p in zip(names, parts, strict=True))
    print(f"in: {sizes} page={page} used={used} file={len(image)}")

    trailing = len(image) - used - image[used:].count(0)
    if trailing:
        sys.exit(
            f"{args.template}: {trailing} non-zero byte(s) follow the last part at offset {used} "
            "(for example a signature or AVB footer); the repacked image would drop them"
        )
    same = build(image, page, parts)
    diff = [i for i in range(page) if same[i] != image[i]]
    if same[page:] != image[page:used] or not all(ID_START <= i < ID_END for i in diff):
        sys.exit("rebuild check failed: the template is not parsed correctly")
    print(f"rebuild check: body identical, {len(diff)} header byte(s) differ (id field only)")

    with open(args.kernel, "rb") as f:
        parts[0] = f.read()
    new = build(image, page, parts)
    with open(args.out, "wb") as f:
        f.write(new)
    print("out:", len(new), hashlib.sha256(new).hexdigest())


if __name__ == "__main__":
    main()
