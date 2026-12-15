#!/usr/bin/env python3
"""Verify Android sparse conversion by comparing GPT-described disk partitions."""
import os
from pathlib import Path
import struct
import sys
import zlib

CHUNK = 1024 * 1024


def read_gpt(file):
    size = os.fstat(file.fileno()).st_size
    for sector in (512, 4096):
        file.seek(sector)
        header = file.read(sector)
        if header[:8] == b"EFI PART":
            break
    else:
        raise ValueError("Missing primary GPT header")
    if len(header) != sector:
        raise ValueError("Truncated GPT header")
    revision, header_size, header_crc = struct.unpack_from("<III", header, 8)
    if not (92 <= header_size <= sector):
        raise ValueError("Invalid GPT header size")
    check = bytearray(header[:header_size])
    struct.pack_into("<I", check, 16, 0)
    if zlib.crc32(check) & 0xffffffff != header_crc:
        raise ValueError("Primary GPT header CRC mismatch")
    current_lba, backup_lba, first_usable, last_usable = struct.unpack_from("<QQQQ", header, 24)
    entries_lba, count, entry_size, entries_crc = struct.unpack_from("<QIII", header, 72)
    if current_lba != 1 or backup_lba * sector >= size:
        raise ValueError("Invalid GPT header locations")
    if not (0 < count <= 4096 and entry_size == 128):
        raise ValueError("Unsupported GPT partition table")
    file.seek(entries_lba * sector)
    entries = file.read(count * entry_size)
    if len(entries) != count * entry_size or zlib.crc32(entries) & 0xffffffff != entries_crc:
        raise ValueError("GPT partition table CRC mismatch")
    partitions = []
    for offset in range(0, len(entries), entry_size):
        entry = entries[offset:offset + entry_size]
        if entry[:16] == bytes(16):
            continue
        first, last = struct.unpack_from("<QQ", entry, 32)
        if last < first or (last + 1) * sector > size:
            raise ValueError("Partition outside image")
        partitions.append((entry, first * sector, (last - first + 1) * sector))
    if not partitions:
        raise ValueError("GPT has no partitions")
    return sector, header[:header_size], entries, partitions


def compare_ranges(source, restored, ranges):
    for name, offset, length in ranges:
        source.seek(offset)
        restored.seek(offset)
        remaining = length
        while remaining:
            amount = min(CHUNK, remaining)
            left = source.read(amount)
            right = restored.read(amount)
            if len(left) != amount or len(right) != amount:
                raise ValueError(f"Short read in partition {name.hex()}")
            if left != right:
                raise ValueError(f"Partition data differs: {name.hex()} at offset {offset}")
            remaining -= amount


def main(original_path, restored_path):
    with open(original_path, "rb") as original, open(restored_path, "rb") as restored:
        original_sector, original_header, original_entries, original_parts = read_gpt(original)
        restored_sector, restored_header, restored_entries, restored_parts = read_gpt(restored)
        if original_sector != restored_sector:
            raise ValueError("GPT logical sector size changed")
        if original_header != restored_header or original_entries != restored_entries or original_parts != restored_parts:
            raise ValueError("GPT metadata or partition layout changed during sparse conversion")
        compare_ranges(original, restored, original_parts)
    print(f"Sparse image verified: {len(original_parts)} GPT partitions match byte-for-byte")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        raise SystemExit("Usage: verify-sparse.py ORIGINAL.raw RESTORED.raw")
    main(Path(sys.argv[1]), Path(sys.argv[2]))
