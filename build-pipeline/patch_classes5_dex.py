import hashlib
import struct
import zlib

from paths_config import MODIFIED_ASSETS

dex_path = MODIFIED_ASSETS / "classes5.dex"
with open(dex_path, "rb") as f:
    dex = bytearray(f.read())

old_str = b"outputs/efootball/local-club.sqlite3"
new_str = b"outputs/efootball/nonexistent.save04"
assert len(old_str) == len(new_str)

idx = dex.find(old_str)
assert idx != -1
dex[idx : idx + len(new_str)] = new_str
print(f"Replaced string at offset {idx}")

# Recompute SHA-1 (offset 0x0C, 20 bytes) over [0x20:]
sha1 = hashlib.sha1(dex[0x20:]).digest()
dex[0x0C:0x20] = sha1

# Recompute Adler32 (offset 0x08, 4 bytes) over [0x0C:]
adler = zlib.adler32(dex[0x0C:]) & 0xFFFFFFFF
dex[0x08:0x0C] = struct.pack("<I", adler)

with open(dex_path, "wb") as f:
    f.write(dex)

print(f"Saved patched {dex_path} with valid DEX checksum & SHA1!")
