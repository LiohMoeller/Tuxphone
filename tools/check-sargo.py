"""Check Pixel 3a sparse image framing and 512-byte GPT independently."""
import lzma
import struct
import sys
import zlib


def check(ok):
    if not ok:
        sys.exit("Invalid SDM670 sparse image or GPT")


with lzma.open(sys.argv[1]) as f:
    magic, major, _, hs, cs, bs, blocks, chunks, _ = struct.unpack("<I4H4I", f.read(28))
    check(magic == 0xed26ff3a and major == 1 and hs >= 28 and cs >= 12)
    check(bs == 4096 and blocks and chunks)
    f.read(hs-28)
    data = bytearray()
    for i in range(chunks):
        kind, _, count, size = struct.unpack("<2H2I", f.read(cs)[:12])
        check(count and kind in (0xcac1, 0xcac2, 0xcac3))
        length = count * bs
        n = min(length, 1048576-len(data))
        check(size == cs + (length if kind == 0xcac1 else 4 if kind == 0xcac2 else 0))
        if kind == 0xcac1:
            data.extend(f.read(n))
        else:
            data.extend((f.read(4) if kind == 0xcac2 else bytes(4)) * (n//4))
        if len(data) >= 1048576:
            break

check(data[512:520] == b"EFI PART")
size, crc = struct.unpack_from("<II", data, 524)
data[528:532] = bytes(4)
check(92 <= size <= 512 and zlib.crc32(data[512:512+size]) == crc)
start, count, stride, crc = struct.unpack_from("<QIII", data, 584)
end = start*512 + count*stride
check(start >= 2 and count and stride >= 128 and end <= len(data))
table = data[start*512:end]
check(zlib.crc32(table) == crc and any(table))
for offset in range(0, len(table), stride):
    name = table[offset+56:offset+128].decode('utf-16le').split(chr(0))[0]
    check(len(name.encode("utf-16le")) <= 48)
print("SDM670 GPT checked, expanded bytes:", blocks*bs)
