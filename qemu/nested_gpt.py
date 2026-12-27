"""Disposable nested GPT fixture: 512-byte outer disk, 4096-byte userdata GPT."""
import struct
import uuid
import zlib

MiB = 1024 * 1024
OUTER_UUID = "0c94616d-bcdc-4d1b-bc36-f5cf31e776e2"
OUTER_LABEL = "Tuxphone-QA-Android-userdata"
INNER_ESP = "Tuxphone-QA-Nested-ESP"
INNER_ROOT = "Tuxphone-QA-Nested-root"
ESP_TYPE = "c12a7328-f81f-11d2-ba4b-00a0c93ec93b"
ROOT_TYPE = "b921b045-1df0-41c3-af44-4c6f280d3fae"
LINUX_TYPE = "0fc63daf-8483-4772-8e79-3d69d8477de4"


def write_gpt(stream, offset, size, sector, disk_uuid, entries):
    """Write real primary and backup GPTs into a bounded, preallocated file."""
    total = size // sector
    table = bytearray(128 * 128)
    blocks = (len(table)+sector-1)//sector
    first, last = 2+blocks, total-2-blocks
    for i, (typ, unique, begin, end, name) in enumerate(entries):
        assert first <= begin <= end <= last
        encoded = name.encode("utf-16-le")
        assert len(encoded) <= 72
        struct.pack_into("<16s16sQQQ72s", table, i*128,
                         uuid.UUID(typ).bytes_le, uuid.UUID(unique).bytes_le,
                         begin, end, 0, encoded.ljust(72, b"\0"))
    crc = zlib.crc32(table)

    def emit(lba, data):
        assert 0 <= lba*sector and lba*sector+len(data) <= size
        stream.seek(offset+lba*sector)
        stream.write(data)

    mbr = bytearray(sector)
    struct.pack_into("<B3sB3sII", mbr, 446, 0, b"\0\x02\0", 0xee,
                     b"\xff\xff\xff", 1, min(total-1, 0xffffffff))
    mbr[510:512] = b"\x55\xaa"
    emit(0, mbr)
    for here, other, table_lba in ((1, total-1, 2), (total-1, 1, total-1-blocks)):
        header = bytearray(sector)
        struct.pack_into("<8sIIIIQQQQ16sQIII", header, 0, b"EFI PART",
                         0x00010000, 92, 0, 0, here, other, first, last,
                         uuid.UUID(disk_uuid).bytes_le, table_lba, 128, 128, crc)
        struct.pack_into("<I", header, 16, zlib.crc32(header[:92]))
        emit(here, header)
        emit(table_lba, table)


def create(path):
    with path.open("xb") as stream:
        stream.truncate(64*MiB)
        write_gpt(stream, 0, 64*MiB, 512, "5174d343-4d26-4e4f-aa88-843a6b70f6e9", [
            (LINUX_TYPE, OUTER_UUID, 2048, 2048+32*MiB//512-1, OUTER_LABEL),
        ])
        write_gpt(stream, MiB, 32*MiB, 4096, "6e3bed60-0117-4062-96ee-b6d3f8895d00", [
            (ESP_TYPE, "a7a66369-1e69-4e0b-b494-42c0f4f92ed1", 256, 1023, INNER_ESP),
            (ROOT_TYPE, "66a6d212-70c3-4da2-8996-62d244940110", 1024, 2047, INNER_ROOT),
        ])
