"""Lossless UE 4.27 IoStore v2 repacker and face-asset patcher for pc3700_mobile_and.

Target container (measured from 73efootball_V14.apk):
  assets/gateway-release/custom-resources/legends-v10/pc3700_mobile_and.{utoc,ucas}
  - Format: UE 4.27 IoStore v2 (Version=2, TocHeaderSize=144, ContainerFlags=0x09 Compressed|Indexed)
  - Unencrypted, unsigned, single partition (PartitionCount=1)
  - Entries: 4,955 (4,954 .uasset packages + 1 ContainerHeader chunk type=10)
  - CompressionBlockSize: 65,536 bytes; CompressionMethods: ['Zlib'] (level 9, header 78 da)
  - Physical block alignment in .ucas: 16 bytes (zero-padded, including EOF)
  - Tail metadata: 4,955 * 33 bytes FIoStoreTocEntryMeta = 20B BLAKE3-160(uncompressed) + 12B zero + 1B flags
"""

from __future__ import annotations

import argparse
import hashlib
import os
import struct
import tempfile
import time
import zipfile
import zlib
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Dict, Iterable, List, Optional, Tuple, Union

import numpy as np

try:
    import blake3 as _blake3_mod  # type: ignore
except ImportError:
    _blake3_mod = None


from paths_config import APKS_DIR, MODIFIED_ASSETS

DEFAULT_APK_PATH = Path(os.environ.get("HAYO_SRC_APK", str(APKS_DIR / "73efootball_V14.apk")))
APK_PC3700_DIR = "assets/gateway-release/custom-resources/legends-v10"
DEFAULT_OUT_DIR = MODIFIED_ASSETS

TOC_MAGIC = b"-==--==--==--==-"
TOC_HEADER_FMT = "<16sBBHIIIIIIIIIQ16sBBHIQ6Q"
TOC_HEADER_SIZE = struct.calcsize(TOC_HEADER_FMT)
assert TOC_HEADER_SIZE == 144

FLAG_COMPRESSED = 0x01
FLAG_ENCRYPTED = 0x02
FLAG_SIGNED = 0x04
FLAG_INDEXED = 0x08

META_FLAG_COMPRESSED = 0x01
META_FLAG_MEMORY_MAPPED = 0x02

NONE_INDEX = 0xFFFFFFFF
UCAS_BLOCK_ALIGN = 16


# ---------------------------------------------------------------------------
# Pure-Python BLAKE3 (with optional C-extension fast path)
# Verified 71/71 against pc3700_mobile_and.utoc FIoChunkHash entries (2KB..2.8MB)
# ---------------------------------------------------------------------------

_B3_IV = (
    0x6A09E667, 0xBB67AE85, 0x3C6EF372, 0xA54FF53A,
    0x510E527F, 0x9B05688C, 0x1F83D9AB, 0x5BE0CD19,
)
_B3_CHUNK_START = 1 << 0
_B3_CHUNK_END = 1 << 1
_B3_PARENT = 1 << 2
_B3_ROOT = 1 << 3
_UNPACK16 = struct.Struct("<16I").unpack_from
_PACK16 = struct.Struct("<16I").pack


def _b3_compress(
    cv: Tuple[int, ...],
    m: Tuple[int, ...],
    counter: int,
    block_len: int,
    flags: int,
) -> Tuple[int, ...]:
    s0, s1, s2, s3, s4, s5, s6, s7 = cv
    s8, s9, s10, s11 = _B3_IV[0], _B3_IV[1], _B3_IV[2], _B3_IV[3]
    s12 = counter & 0xFFFFFFFF
    s13 = (counter >> 32) & 0xFFFFFFFF
    s14 = block_len
    s15 = flags
    for r in range(7):
        s0 = (s0 + s4 + m[0]) & 0xFFFFFFFF; t = s12 ^ s0; s12 = ((t >> 16) | (t << 16)) & 0xFFFFFFFF
        s8 = (s8 + s12) & 0xFFFFFFFF; t = s4 ^ s8; s4 = ((t >> 12) | (t << 20)) & 0xFFFFFFFF
        s0 = (s0 + s4 + m[1]) & 0xFFFFFFFF; t = s12 ^ s0; s12 = ((t >> 8) | (t << 24)) & 0xFFFFFFFF
        s8 = (s8 + s12) & 0xFFFFFFFF; t = s4 ^ s8; s4 = ((t >> 7) | (t << 25)) & 0xFFFFFFFF

        s1 = (s1 + s5 + m[2]) & 0xFFFFFFFF; t = s13 ^ s1; s13 = ((t >> 16) | (t << 16)) & 0xFFFFFFFF
        s9 = (s9 + s13) & 0xFFFFFFFF; t = s5 ^ s9; s5 = ((t >> 12) | (t << 20)) & 0xFFFFFFFF
        s1 = (s1 + s5 + m[3]) & 0xFFFFFFFF; t = s13 ^ s1; s13 = ((t >> 8) | (t << 24)) & 0xFFFFFFFF
        s9 = (s9 + s13) & 0xFFFFFFFF; t = s5 ^ s9; s5 = ((t >> 7) | (t << 25)) & 0xFFFFFFFF

        s2 = (s2 + s6 + m[4]) & 0xFFFFFFFF; t = s14 ^ s2; s14 = ((t >> 16) | (t << 16)) & 0xFFFFFFFF
        s10 = (s10 + s14) & 0xFFFFFFFF; t = s6 ^ s10; s6 = ((t >> 12) | (t << 20)) & 0xFFFFFFFF
        s2 = (s2 + s6 + m[5]) & 0xFFFFFFFF; t = s14 ^ s2; s14 = ((t >> 8) | (t << 24)) & 0xFFFFFFFF
        s10 = (s10 + s14) & 0xFFFFFFFF; t = s6 ^ s10; s6 = ((t >> 7) | (t << 25)) & 0xFFFFFFFF

        s3 = (s3 + s7 + m[6]) & 0xFFFFFFFF; t = s15 ^ s3; s15 = ((t >> 16) | (t << 16)) & 0xFFFFFFFF
        s11 = (s11 + s15) & 0xFFFFFFFF; t = s7 ^ s11; s7 = ((t >> 12) | (t << 20)) & 0xFFFFFFFF
        s3 = (s3 + s7 + m[7]) & 0xFFFFFFFF; t = s15 ^ s3; s15 = ((t >> 8) | (t << 24)) & 0xFFFFFFFF
        s11 = (s11 + s15) & 0xFFFFFFFF; t = s7 ^ s11; s7 = ((t >> 7) | (t << 25)) & 0xFFFFFFFF

        s0 = (s0 + s5 + m[8]) & 0xFFFFFFFF; t = s15 ^ s0; s15 = ((t >> 16) | (t << 16)) & 0xFFFFFFFF
        s10 = (s10 + s15) & 0xFFFFFFFF; t = s5 ^ s10; s5 = ((t >> 12) | (t << 20)) & 0xFFFFFFFF
        s0 = (s0 + s5 + m[9]) & 0xFFFFFFFF; t = s15 ^ s0; s15 = ((t >> 8) | (t << 24)) & 0xFFFFFFFF
        s10 = (s10 + s15) & 0xFFFFFFFF; t = s5 ^ s10; s5 = ((t >> 7) | (t << 25)) & 0xFFFFFFFF

        s1 = (s1 + s6 + m[10]) & 0xFFFFFFFF; t = s12 ^ s1; s12 = ((t >> 16) | (t << 16)) & 0xFFFFFFFF
        s11 = (s11 + s12) & 0xFFFFFFFF; t = s6 ^ s11; s6 = ((t >> 12) | (t << 20)) & 0xFFFFFFFF
        s1 = (s1 + s6 + m[11]) & 0xFFFFFFFF; t = s12 ^ s1; s12 = ((t >> 8) | (t << 24)) & 0xFFFFFFFF
        s11 = (s11 + s12) & 0xFFFFFFFF; t = s6 ^ s11; s6 = ((t >> 7) | (t << 25)) & 0xFFFFFFFF

        s2 = (s2 + s7 + m[12]) & 0xFFFFFFFF; t = s13 ^ s2; s13 = ((t >> 16) | (t << 16)) & 0xFFFFFFFF
        s8 = (s8 + s13) & 0xFFFFFFFF; t = s7 ^ s8; s7 = ((t >> 12) | (t << 20)) & 0xFFFFFFFF
        s2 = (s2 + s7 + m[13]) & 0xFFFFFFFF; t = s13 ^ s2; s13 = ((t >> 8) | (t << 24)) & 0xFFFFFFFF
        s8 = (s8 + s13) & 0xFFFFFFFF; t = s7 ^ s8; s7 = ((t >> 7) | (t << 25)) & 0xFFFFFFFF

        s3 = (s3 + s4 + m[14]) & 0xFFFFFFFF; t = s14 ^ s3; s14 = ((t >> 16) | (t << 16)) & 0xFFFFFFFF
        s9 = (s9 + s14) & 0xFFFFFFFF; t = s4 ^ s9; s4 = ((t >> 12) | (t << 20)) & 0xFFFFFFFF
        s3 = (s3 + s4 + m[15]) & 0xFFFFFFFF; t = s14 ^ s3; s14 = ((t >> 8) | (t << 24)) & 0xFFFFFFFF
        s9 = (s9 + s14) & 0xFFFFFFFF; t = s4 ^ s9; s4 = ((t >> 7) | (t << 25)) & 0xFFFFFFFF

        if r < 6:
            m = (
                m[2], m[6], m[3], m[10], m[7], m[0], m[4], m[13],
                m[1], m[11], m[12], m[5], m[9], m[14], m[15], m[8],
            )
    return (
        s0 ^ s8, s1 ^ s9, s2 ^ s10, s3 ^ s11,
        s4 ^ s12, s5 ^ s13, s6 ^ s14, s7 ^ s15,
        s8 ^ cv[0], s9 ^ cv[1], s10 ^ cv[2], s11 ^ cv[3],
        s12 ^ cv[4], s13 ^ cv[5], s14 ^ cv[6], s15 ^ cv[7],
    )


def blake3_160(data: bytes) -> bytes:
    """Return 20-byte BLAKE3 digest matching UE 4.27 FIoChunkHash."""
    if _blake3_mod is not None:
        return _blake3_mod.blake3(data).digest(length=20)

    mv = memoryview(data)
    n = len(mv)
    if n == 0:
        out = _b3_compress(_B3_IV, (0,) * 16, 0, 0, _B3_CHUNK_START | _B3_CHUNK_END | _B3_ROOT)
        return _PACK16(*out)[:20]

    cv_stack: List[Tuple[int, ...]] = []
    chunk_counter = 0
    pos = 0
    while pos < n:
        end = pos + 1024
        if end > n:
            end = n
        is_last = end == n
        chunk_len = end - pos
        cv = _B3_IV
        cpos = pos
        blocks_in_chunk = (chunk_len + 63) // 64
        for bi in range(blocks_in_chunk):
            b_end = cpos + 64
            if b_end <= end:
                words = _UNPACK16(mv, cpos)
                blen = 64
            else:
                blk = bytes(mv[cpos:end])
                blen = len(blk)
                words = _UNPACK16(blk + b"\x00" * (64 - blen), 0)
            cpos = b_end
            fl = 0
            if bi == 0:
                fl |= _B3_CHUNK_START
            if bi == blocks_in_chunk - 1:
                fl |= _B3_CHUNK_END
                if is_last and not cv_stack:
                    out = _b3_compress(cv, words, chunk_counter, blen, fl | _B3_ROOT)
                    return _PACK16(*out)[:20]
            cv = _b3_compress(cv, words, chunk_counter, blen, fl)[:8]
        chunk_counter += 1
        pos = end
        if not is_last:
            tc = chunk_counter
            while (tc & 1) == 0:
                left = cv_stack.pop()
                cv = _b3_compress(_B3_IV, left + cv, 0, 64, _B3_PARENT)[:8]
                tc >>= 1
            cv_stack.append(cv)
        else:
            while len(cv_stack) > 1:
                left = cv_stack.pop()
                cv = _b3_compress(_B3_IV, left + cv, 0, 64, _B3_PARENT)[:8]
            left = cv_stack.pop()
            out = _b3_compress(_B3_IV, left + cv, 0, 64, _B3_PARENT | _B3_ROOT)
            return _PACK16(*out)[:20]
    raise AssertionError("Unreachable in blake3_160")


def io_chunk_hash(data: bytes) -> bytes:
    """Return 32-byte UE 4.27 FIoChunkHash (20-byte BLAKE3-160 + 12 zero bytes)."""
    return blake3_160(data) + b"\x00" * 12


# ---------------------------------------------------------------------------
# UE 4.27 IoStore v2 Data Structures
# ---------------------------------------------------------------------------

@dataclass
class TocHeader:
    magic: bytes
    version: int
    reserved0: int
    reserved1: int
    header_size: int
    entry_count: int
    compressed_block_count: int
    compressed_block_entry_size: int
    compression_method_count: int
    compression_method_name_len: int
    compression_block_size: int
    directory_index_size: int
    partition_count: int
    container_id: int
    encryption_key_guid: bytes
    container_flags: int
    reserved3: int
    reserved4: int
    reserved5: int
    partition_size: int
    reserved6: Tuple[int, int, int, int, int, int]

    @classmethod
    def unpack(cls, buf: bytes) -> "TocHeader":
        if len(buf) < TOC_HEADER_SIZE:
            raise ValueError(f"utoc buffer too short for header: {len(buf)} < {TOC_HEADER_SIZE}")
        vals = struct.unpack_from(TOC_HEADER_FMT, buf, 0)
        hdr = cls(
            magic=vals[0],
            version=vals[1],
            reserved0=vals[2],
            reserved1=vals[3],
            header_size=vals[4],
            entry_count=vals[5],
            compressed_block_count=vals[6],
            compressed_block_entry_size=vals[7],
            compression_method_count=vals[8],
            compression_method_name_len=vals[9],
            compression_block_size=vals[10],
            directory_index_size=vals[11],
            partition_count=vals[12],
            container_id=vals[13],
            encryption_key_guid=vals[14],
            container_flags=vals[15],
            reserved3=vals[16],
            reserved4=vals[17],
            reserved5=vals[18],
            partition_size=vals[19],
            reserved6=vals[20:26],
        )
        hdr.validate()
        return hdr

    def validate(self) -> None:
        if self.magic != TOC_MAGIC:
            raise ValueError(f"Invalid IoStore TOC magic: {self.magic!r}")
        if self.version != 2:
            raise ValueError(f"Unsupported IoStore TOC version: {self.version} (expected 2)")
        if self.header_size != TOC_HEADER_SIZE:
            raise ValueError(f"Unexpected TocHeaderSize: {self.header_size} (expected {TOC_HEADER_SIZE})")
        if self.compressed_block_entry_size != 12:
            raise ValueError(f"Unexpected TocCompressedBlockEntrySize: {self.compressed_block_entry_size}")
        if self.partition_count != 1:
            raise ValueError(f"Multi-partition containers unsupported: PartitionCount={self.partition_count}")
        if self.container_flags & FLAG_ENCRYPTED:
            raise ValueError(f"Encrypted IoStore container refused (ContainerFlags=0x{self.container_flags:02x})")
        if self.container_flags & FLAG_SIGNED:
            raise ValueError(f"Signed IoStore container refused (ContainerFlags=0x{self.container_flags:02x})")
        if self.compression_block_size <= 0:
            raise ValueError(f"Invalid CompressionBlockSize: {self.compression_block_size}")

    def pack(self, *, compressed_block_count: Optional[int] = None) -> bytes:
        blk_cnt = self.compressed_block_count if compressed_block_count is None else compressed_block_count
        return struct.pack(
            TOC_HEADER_FMT,
            self.magic,
            self.version,
            self.reserved0,
            self.reserved1,
            self.header_size,
            self.entry_count,
            blk_cnt,
            self.compressed_block_entry_size,
            self.compression_method_count,
            self.compression_method_name_len,
            self.compression_block_size,
            self.directory_index_size,
            self.partition_count,
            self.container_id,
            self.encryption_key_guid,
            self.container_flags,
            self.reserved3,
            self.reserved4,
            self.reserved5,
            self.partition_size,
            *self.reserved6,
        )


@dataclass(frozen=True)
class CompressionBlock:
    offset: int
    compressed_size: int
    uncompressed_size: int
    compression_method: int

    def pack(self) -> bytes:
        if not (0 <= self.offset < (1 << 40)):
            raise ValueError(f"Block offset out of 40-bit range: {self.offset}")
        if not (0 <= self.compressed_size < (1 << 24)):
            raise ValueError(f"Block compressed_size out of 24-bit range: {self.compressed_size}")
        if not (0 <= self.uncompressed_size < (1 << 24)):
            raise ValueError(f"Block uncompressed_size out of 24-bit range: {self.uncompressed_size}")
        if not (0 <= self.compression_method < 256):
            raise ValueError(f"Block compression_method out of byte range: {self.compression_method}")
        return (
            self.offset.to_bytes(5, "little")
            + self.compressed_size.to_bytes(3, "little")
            + self.uncompressed_size.to_bytes(3, "little")
            + bytes((self.compression_method,))
        )


def _read_fstring(buf: bytes, pos: int) -> Tuple[str, int]:
    n = struct.unpack_from("<i", buf, pos)[0]
    pos += 4
    if n > 0:
        s = buf[pos : pos + n - 1].decode("utf-8", errors="replace")
        return s, pos + n
    if n < 0:
        cnt = -n
        s = buf[pos : pos + (cnt - 1) * 2].decode("utf-16le", errors="replace")
        return s, pos + cnt * 2
    return "", pos


def _align_up(value: int, alignment: int) -> int:
    rem = value % alignment
    return value if rem == 0 else value + (alignment - rem)


class IoStoreContainer:
    """Lossless reader and repacker for UE 4.27 IoStore v2 containers."""

    def __init__(self, utoc_bytes: bytes, ucas_bytes: bytes) -> None:
        self.utoc_bytes = utoc_bytes
        self.ucas_bytes = ucas_bytes

        self.header = TocHeader.unpack(utoc_bytes)
        h = self.header
        pos = h.header_size

        # 1. ChunkIds (entry_count * 12 bytes)
        cids_end = pos + h.entry_count * 12
        self.chunk_ids: List[bytes] = [
            utoc_bytes[pos + i * 12 : pos + (i + 1) * 12] for i in range(h.entry_count)
        ]
        pos = cids_end

        # 2. ChunkOffsetLengths (entry_count * 10 bytes: 5B BE offset, 5B BE length)
        ol_end = pos + h.entry_count * 10
        self.offset_lengths: List[Tuple[int, int]] = []
        for i in range(h.entry_count):
            b = utoc_bytes[pos + i * 10 : pos + (i + 1) * 10]
            self.offset_lengths.append((
                int.from_bytes(b[0:5], "big"),
                int.from_bytes(b[5:10], "big"),
            ))
        pos = ol_end

        # 3. CompressionBlocks (compressed_block_count * 12 bytes)
        blk_end = pos + h.compressed_block_count * 12
        self.blocks: List[CompressionBlock] = []
        ucas_len = len(ucas_bytes)
        for i in range(h.compressed_block_count):
            b = utoc_bytes[pos + i * 12 : pos + (i + 1) * 12]
            blk = CompressionBlock(
                offset=int.from_bytes(b[0:5], "little"),
                compressed_size=int.from_bytes(b[5:8], "little"),
                uncompressed_size=int.from_bytes(b[8:11], "little"),
                compression_method=b[11],
            )
            if blk.offset + blk.compressed_size > ucas_len:
                raise ValueError(
                    f"CompressionBlock[{i}] exceeds ucas size: "
                    f"{blk.offset}+{blk.compressed_size} > {ucas_len}"
                )
            self.blocks.append(blk)
        pos = blk_end

        # 4. CompressionMethods (method_count * method_name_len bytes)
        mth_end = pos + h.compression_method_count * h.compression_method_name_len
        self.compression_methods_raw: bytes = utoc_bytes[pos:mth_end]
        self.compression_methods: List[str] = [
            utoc_bytes[pos + i * h.compression_method_name_len : pos + (i + 1) * h.compression_method_name_len]
            .split(b"\x00", 1)[0]
            .decode("ascii")
            for i in range(h.compression_method_count)
        ]
        pos = mth_end

        # 5. DirectoryIndex (directory_index_size bytes, when Indexed flag is set)
        dir_end = pos + h.directory_index_size
        if dir_end > len(utoc_bytes):
            raise ValueError(f"DirectoryIndex exceeds utoc size: {dir_end} > {len(utoc_bytes)}")
        self.directory_index_raw: bytes = utoc_bytes[pos:dir_end]
        pos = dir_end

        self.mount_point: str = ""
        self.path_to_toc_idx: Dict[str, int] = {}
        self.toc_idx_to_path: Dict[int, str] = {}
        if h.directory_index_size > 0:
            self._parse_directory_index(self.directory_index_raw)

        # 6. ChunkMetas tail (entry_count * 33 bytes: 32B FIoChunkHash + 1B Flags)
        rem = len(utoc_bytes) - pos
        expected_meta_bytes = h.entry_count * 33
        if rem == expected_meta_bytes:
            self.has_chunk_metas = True
            self.chunk_metas: List[bytes] = [
                utoc_bytes[pos + i * 33 : pos + (i + 1) * 33] for i in range(h.entry_count)
            ]
            pos += expected_meta_bytes
        elif rem == 0:
            self.has_chunk_metas = False
            self.chunk_metas = []
        else:
            raise ValueError(
                f"Unexpected trailing bytes after DirectoryIndex: {rem} "
                f"(expected 0 or {expected_meta_bytes} = {h.entry_count}*33)"
            )

        if pos != len(utoc_bytes):
            raise ValueError(f"Unparsed utoc trailing bytes: pos={pos}, len={len(utoc_bytes)}")

        self._validate_chunk_block_invariants()

    @classmethod
    def from_files(cls, utoc_path: Path, ucas_path: Path) -> "IoStoreContainer":
        return cls(utoc_path.read_bytes(), ucas_path.read_bytes())

    @classmethod
    def from_apk(
        cls,
        apk_path: Path = DEFAULT_APK_PATH,
        utoc_member: str = f"{APK_PC3700_DIR}/pc3700_mobile_and.utoc",
        ucas_member: str = f"{APK_PC3700_DIR}/pc3700_mobile_and.ucas",
    ) -> "IoStoreContainer":
        with zipfile.ZipFile(apk_path, "r") as zf:
            utoc_bytes = zf.read(utoc_member)
            ucas_bytes = zf.read(ucas_member)
        return cls(utoc_bytes, ucas_bytes)

    def _parse_directory_index(self, buf: bytes) -> None:
        dpos = 0
        self.mount_point, dpos = _read_fstring(buf, dpos)
        dir_cnt = struct.unpack_from("<I", buf, dpos)[0]
        dpos += 4
        dir_entries = [struct.unpack_from("<IIII", buf, dpos + i * 16) for i in range(dir_cnt)]
        dpos += dir_cnt * 16

        file_cnt = struct.unpack_from("<I", buf, dpos)[0]
        dpos += 4
        file_entries = [struct.unpack_from("<III", buf, dpos + i * 12) for i in range(file_cnt)]
        dpos += file_cnt * 12

        str_cnt = struct.unpack_from("<I", buf, dpos)[0]
        dpos += 4
        strings: List[str] = []
        for _ in range(str_cnt):
            s, dpos = _read_fstring(buf, dpos)
            strings.append(s)

        if dpos != len(buf):
            raise ValueError(f"DirectoryIndex parse mismatch: consumed {dpos} != {len(buf)}")

        def walk(dir_idx: int, prefix: str) -> None:
            name_idx, first_child, _next_sib, first_file = dir_entries[dir_idx]
            dname = strings[name_idx] if name_idx != NONE_INDEX else ""
            cur = f"{prefix}/{dname}".lstrip("/") if dname else prefix
            f_idx = first_file
            while f_idx != NONE_INDEX:
                fn_idx, next_f, toc_idx = file_entries[f_idx]
                full = f"{cur}/{strings[fn_idx]}".lstrip("/")
                self.path_to_toc_idx[full] = toc_idx
                self.toc_idx_to_path[toc_idx] = full
                f_idx = next_f
            c_idx = first_child
            while c_idx != NONE_INDEX:
                walk(c_idx, cur)
                c_idx = dir_entries[c_idx][2]

        if dir_cnt > 0:
            walk(0, "")

    def _validate_chunk_block_invariants(self) -> None:
        cb_sz = self.header.compression_block_size
        blk_cnt = len(self.blocks)
        seen_blocks: Dict[int, int] = {}
        for toc_idx, (off, length) in enumerate(self.offset_lengths):
            if off % cb_sz != 0:
                raise ValueError(
                    f"Entry {toc_idx} logical offset {off} is not aligned to CompressionBlockSize={cb_sz}; "
                    f"shared-block repacking is not supported"
                )
            if length == 0:
                continue
            first_blk = off // cb_sz
            last_blk = (off + length - 1) // cb_sz
            if last_blk >= blk_cnt:
                raise ValueError(f"Entry {toc_idx} block range {first_blk}..{last_blk} >= blk_cnt={blk_cnt}")
            for bi in range(first_blk, last_blk + 1):
                if bi in seen_blocks:
                    raise ValueError(f"CompressionBlock[{bi}] shared by entries {seen_blocks[bi]} and {toc_idx}")
                seen_blocks[bi] = toc_idx
        if len(seen_blocks) != blk_cnt:
            raise ValueError(f"Unreferenced CompressionBlocks detected: {len(seen_blocks)} referenced != {blk_cnt}")

    def resolve_entry(self, key: Union[int, str]) -> int:
        """Resolve a toc_idx, exact mounted path, or unique path suffix to toc_idx."""
        if isinstance(key, int):
            if not (0 <= key < self.header.entry_count):
                raise KeyError(f"toc_idx out of range: {key}")
            return key
        norm = key.replace("\\", "/").lstrip("/")
        if norm in self.path_to_toc_idx:
            return self.path_to_toc_idx[norm]
        matches = [
            (p, idx) for p, idx in self.path_to_toc_idx.items()
            if p.endswith("/" + norm) or p == norm
        ]
        if len(matches) == 1:
            return matches[0][1]
        if len(matches) > 1:
            raise KeyError(f"Ambiguous asset key {key!r}: matched {[p for p, _ in matches[:5]]}")
        raise KeyError(f"Asset not found in IoStore DirectoryIndex: {key!r}")

    def chunk_block_range(self, toc_idx: int) -> Tuple[int, int]:
        off, length = self.offset_lengths[toc_idx]
        if length == 0:
            return (off // self.header.compression_block_size, -1)
        cb_sz = self.header.compression_block_size
        return (off // cb_sz, (off + length - 1) // cb_sz)

    def read_chunk(self, key: Union[int, str]) -> bytes:
        toc_idx = self.resolve_entry(key)
        off, length = self.offset_lengths[toc_idx]
        if length == 0:
            return b""
        first_blk, last_blk = self.chunk_block_range(toc_idx)
        out = bytearray()
        for bi in range(first_blk, last_blk + 1):
            blk = self.blocks[bi]
            raw = self.ucas_bytes[blk.offset : blk.offset + blk.compressed_size]
            if blk.compression_method == 0:
                dec = raw
            else:
                m_idx = blk.compression_method - 1
                if not (0 <= m_idx < len(self.compression_methods)):
                    raise ValueError(f"Unknown compression method index {blk.compression_method} in block {bi}")
                m_name = self.compression_methods[m_idx]
                if m_name != "Zlib":
                    raise ValueError(f"Unsupported compression method {m_name!r} in block {bi}")
                dec = zlib.decompress(raw)
            if len(dec) != blk.uncompressed_size:
                raise ValueError(
                    f"Block {bi} decompressed length {len(dec)} != header uncompressed_size {blk.uncompressed_size}"
                )
            out.extend(dec)
        start = off % self.header.compression_block_size
        result = bytes(out[start : start + length])
        if len(result) != length:
            raise ValueError(f"Entry {toc_idx} decoded length {len(result)} != expected {length}")
        return result

    def verify_chunk_hash(self, key: Union[int, str], data: Optional[bytes] = None) -> bool:
        toc_idx = self.resolve_entry(key)
        if not self.has_chunk_metas:
            return True
        if data is None:
            data = self.read_chunk(toc_idx)
        expected = self.chunk_metas[toc_idx][:32]
        return io_chunk_hash(data) == expected

    def repack(
        self,
        replacements: Dict[Union[int, str], bytes],
        out_utoc_path: Path,
        out_ucas_path: Path,
        zlib_level: int = 9,
    ) -> Dict[str, object]:
        """Repack container losslessly, replacing only the specified entries.

        Untouched entries have their original compressed blocks copied verbatim from ucas
        and their original 33-byte ChunkMeta preserved verbatim. Replaced entries are
        split into CompressionBlockSize blocks, compressed with Zlib (falling back to
        uncompressed if compression doesn't shrink a block), 16-byte aligned in ucas,
        and given freshly computed BLAKE3-160 FIoChunkHash metadata.
        """
        resolved_repl: Dict[int, bytes] = {}
        for k, v in replacements.items():
            tidx = self.resolve_entry(k)
            if tidx in resolved_repl:
                raise ValueError(f"Duplicate replacement for toc_idx={tidx}")
            if not isinstance(v, (bytes, bytearray)):
                raise TypeError(f"Replacement payload for toc_idx={tidx} must be bytes")
            resolved_repl[tidx] = bytes(v)

        zlib_method_idx = 0
        for idx, m_name in enumerate(self.compression_methods, start=1):
            if m_name == "Zlib":
                zlib_method_idx = idx
                break
        if resolved_repl and zlib_method_idx == 0:
            raise ValueError("Container does not declare 'Zlib' compression method")

        h = self.header
        cb_sz = h.compression_block_size
        entry_cnt = h.entry_count

        # Walk entries in logical offset order so block indices stay monotonically aligned
        # with ChunkOffsetLengths (verified exact 0..entry_cnt-1 in pc3700).
        ordered_indices = sorted(range(entry_cnt), key=lambda i: self.offset_lengths[i][0])

        new_offset_lengths: List[Tuple[int, int]] = [(0, 0)] * entry_cnt
        new_chunk_metas: List[bytes] = list(self.chunk_metas) if self.has_chunk_metas else []
        new_blocks: List[CompressionBlock] = []

        out_utoc_path.parent.mkdir(parents=True, exist_ok=True)
        out_ucas_path.parent.mkdir(parents=True, exist_ok=True)
        tmp_ucas = out_ucas_path.with_suffix(out_ucas_path.suffix + ".tmp")
        tmp_utoc = out_utoc_path.with_suffix(out_utoc_path.suffix + ".tmp")

        ucas_mv = memoryview(self.ucas_bytes)
        logical_off = 0
        phys_off = 0

        try:
            with open(tmp_ucas, "wb") as f_ucas:
                for toc_idx in ordered_indices:
                    if toc_idx not in resolved_repl:
                        # Untouched entry: verbatim compressed block copy + exact meta preservation
                        orig_off, orig_len = self.offset_lengths[toc_idx]
                        new_offset_lengths[toc_idx] = (logical_off, orig_len)
                        if orig_len > 0:
                            first_blk, last_blk = self.chunk_block_range(toc_idx)
                            for bi in range(first_blk, last_blk + 1):
                                blk = self.blocks[bi]
                                aligned = _align_up(phys_off, UCAS_BLOCK_ALIGN)
                                if aligned > phys_off:
                                    f_ucas.write(b"\x00" * (aligned - phys_off))
                                    phys_off = aligned
                                f_ucas.write(ucas_mv[blk.offset : blk.offset + blk.compressed_size])
                                new_blocks.append(CompressionBlock(
                                    offset=phys_off,
                                    compressed_size=blk.compressed_size,
                                    uncompressed_size=blk.uncompressed_size,
                                    compression_method=blk.compression_method,
                                ))
                                phys_off += blk.compressed_size
                            num_blks = last_blk - first_blk + 1
                            logical_off += num_blks * cb_sz
                    else:
                        # Replaced entry: re-chunk, Zlib-compress, align-16, update BLAKE3-160 meta
                        new_data = resolved_repl[toc_idx]
                        new_len = len(new_data)
                        new_offset_lengths[toc_idx] = (logical_off, new_len)
                        any_compressed = False
                        num_blks = 0
                        for pos in range(0, new_len, cb_sz):
                            chunk_slice = new_data[pos : pos + cb_sz]
                            usz = len(chunk_slice)
                            comp = zlib.compress(chunk_slice, zlib_level)
                            if len(comp) < usz:
                                payload = comp
                                mth = zlib_method_idx
                                any_compressed = True
                            else:
                                payload = chunk_slice
                                mth = 0
                            aligned = _align_up(phys_off, UCAS_BLOCK_ALIGN)
                            if aligned > phys_off:
                                f_ucas.write(b"\x00" * (aligned - phys_off))
                                phys_off = aligned
                            f_ucas.write(payload)
                            new_blocks.append(CompressionBlock(
                                offset=phys_off,
                                compressed_size=len(payload),
                                uncompressed_size=usz,
                                compression_method=mth,
                            ))
                            phys_off += len(payload)
                            num_blks += 1
                        logical_off += num_blks * cb_sz

                        if self.has_chunk_metas:
                            orig_flags = self.chunk_metas[toc_idx][32]
                            new_flags = (orig_flags & ~META_FLAG_COMPRESSED) | (
                                META_FLAG_COMPRESSED if any_compressed else 0
                            )
                            new_chunk_metas[toc_idx] = io_chunk_hash(new_data) + bytes((new_flags,))

                # Pad final .ucas size to 16-byte boundary (matching original UE 4.27 layout)
                final_aligned = _align_up(phys_off, UCAS_BLOCK_ALIGN)
                if final_aligned > phys_off:
                    f_ucas.write(b"\x00" * (final_aligned - phys_off))
                    phys_off = final_aligned
                f_ucas.flush()
                os.fsync(f_ucas.fileno())

            # Assemble new .utoc
            utoc_parts: List[bytes] = []
            utoc_parts.append(h.pack(compressed_block_count=len(new_blocks)))
            utoc_parts.extend(self.chunk_ids)
            for off, length in new_offset_lengths:
                utoc_parts.append(off.to_bytes(5, "big") + length.to_bytes(5, "big"))
            for blk in new_blocks:
                utoc_parts.append(blk.pack())
            utoc_parts.append(self.compression_methods_raw)
            utoc_parts.append(self.directory_index_raw)
            if self.has_chunk_metas:
                utoc_parts.extend(new_chunk_metas)

            utoc_out = b"".join(utoc_parts)
            with open(tmp_utoc, "wb") as f_utoc:
                f_utoc.write(utoc_out)
                f_utoc.flush()
                os.fsync(f_utoc.fileno())

            os.replace(tmp_ucas, out_ucas_path)
            os.replace(tmp_utoc, out_utoc_path)
        except BaseException:
            for tmp_p in (tmp_ucas, tmp_utoc):
                if tmp_p.exists():
                    try:
                        tmp_p.unlink()
                    except OSError:
                        pass
            raise

        return {
            "entries": entry_cnt,
            "replaced_count": len(resolved_repl),
            "orig_blocks": len(self.blocks),
            "new_blocks": len(new_blocks),
            "utoc_size": len(utoc_out),
            "ucas_size": phys_off,
            "utoc_sha256": hashlib.sha256(utoc_out).hexdigest(),
            "ucas_sha256": _sha256_file(out_ucas_path),
        }


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fp:
        while True:
            buf = fp.read(1 << 20)
            if not buf:
                break
            h.update(buf)
    return h.hexdigest()


# ---------------------------------------------------------------------------
# UE 4.27 Zen Asset Parsers & Verified Face Patchers (56322 & 56323)
# ---------------------------------------------------------------------------

REALFACE_PREFIX = "PesMobile/Content/Assets/character/RealFace"


def parse_zen_uasset(data: bytes) -> Tuple[List[str], List[int], Dict[str, Tuple[int, int, bytes]], Tuple[int, ...]]:
    """Parse UE 4.27 Zen PackageSummary, NameMap, ImportMap, and ExportMap."""
    fields = struct.unpack_from("<QQIIiiiiiiiiii", data, 0)
    cooked_hdr_sz = fields[3]
    nm_off, nm_sz = fields[4], fields[5]
    imp_off, exp_off, eb_off, gd_off, gd_sz = fields[8], fields[9], fields[10], fields[11], fields[12]

    names: List[str] = []
    p = nm_off
    nm_end = nm_off + nm_sz
    while p < nm_end:
        hdr = struct.unpack_from(">H", data, p)[0]
        p += 2
        ln = hdr & 0x7FFF
        if hdr & 0x8000:
            names.append(data[p : p + ln * 2].decode("utf-16le", errors="replace"))
            p += ln * 2
        else:
            names.append(data[p : p + ln].decode("utf-8", errors="replace"))
            p += ln

    imports = [struct.unpack_from("<Q", data, imp_off + i * 8)[0] for i in range((exp_off - imp_off) // 8)]
    exports: Dict[str, Tuple[int, int, bytes]] = {}
    data_start = gd_off + gd_sz
    for i in range((eb_off - exp_off) // 72):
        cso, css, obj_name = struct.unpack_from("<QQQ", data, exp_off + i * 72)
        oname = names[obj_name & 0xFFFFFFFF]
        foff = data_start + (cso - cooked_hdr_sz)
        exports[oname] = (foff, css, data[foff : foff + css])
    return names, imports, exports, fields


def parse_tex2d_uasset(data: bytes) -> Dict[str, object]:
    """Parse a cooked PF_ETC2_RGB UTexture2D Zen .uasset."""
    fields = struct.unpack_from("<QQIIiiiiiiiiii", data, 0)
    cooked_hdr_sz = fields[3]
    exp_off, eb_off, gd_off, gd_sz = fields[9], fields[10], fields[11], fields[12]
    data_start = gd_off + gd_sz
    cso, css = struct.unpack_from("<QQ", data, exp_off)
    foff = data_start + (cso - cooked_hdr_sz)
    exp = data[foff : foff + css]

    p_fmt = exp.find(b"\x0c\x00\x00\x00PF_ETC2_RGB\x00")
    if p_fmt == -1:
        raise ValueError("Texture2D export does not contain PF_ETC2_RGB pixel format")
    sx, sy, ns = struct.unpack_from("<III", exp, p_fmt - 12)
    skip_off = struct.unpack_from("<q", exp, p_fmt - 20)[0]
    first_mip, num_mips = struct.unpack_from("<ii", exp, p_fmt + 16)
    imp_sz_off = exp.find(struct.pack("<II", sx, sy), 0, p_fmt - 20)
    if imp_sz_off == -1:
        raise ValueError(f"Could not locate ImportedSize ({sx}x{sy}) before FTexturePlatformData")

    pos = p_fmt + 24
    mips = []
    for _ in range(num_mips):
        cooked = struct.unpack_from("<i", exp, pos)[0]
        pos += 4
        bflags, elem_cnt, bulk_sz, bulk_off = struct.unpack_from("<iiiq", exp, pos)
        pos += 20
        raw = exp[pos : pos + bulk_sz]
        pos += bulk_sz
        mw, mh, mz = struct.unpack_from("<iii", exp, pos)
        pos += 12
        mips.append({
            "cooked": cooked,
            "bflags": bflags,
            "elem_cnt": elem_cnt,
            "bulk_sz": bulk_sz,
            "bulk_off": bulk_off,
            "raw": raw,
            "w": mw,
            "h": mh,
            "z": mz,
        })
    tail = exp[pos:]
    return {
        "exp_off": exp_off,
        "eb_off": eb_off,
        "gd_off": gd_off,
        "data_start": data_start,
        "cooked_hdr_sz": cooked_hdr_sz,
        "cso": cso,
        "css": css,
        "foff": foff,
        "exp": exp,
        "p_fmt": p_fmt,
        "sx": sx,
        "sy": sy,
        "ns": ns,
        "skip_off": skip_off,
        "first_mip": first_mip,
        "num_mips": num_mips,
        "imp_sz_off": imp_sz_off,
        "mips": mips,
        "tail": tail,
    }


def _crop_etc2_tl_quarter(raw: bytes, old_w: int, old_h: int) -> bytes:
    """Losslessly extract top-left quarter (old_w//2 x old_h//2) of 8-byte ETC2_RGB 4x4 blocks."""
    bx_old = max(1, old_w // 4)
    by_old = max(1, old_h // 4)
    bx_new = max(1, bx_old // 2)
    by_new = max(1, by_old // 2)
    arr = np.frombuffer(raw, dtype=np.uint8).reshape(by_old, bx_old, 8)
    return arr[:by_new, :bx_new, :].copy().tobytes()


def _copy_etc2_rect(
    dst_raw: bytes,
    src_raw: bytes,
    w: int,
    h: int,
    bx0: int,
    by0: int,
    bw: int,
    bh: int,
) -> bytes:
    bx = max(1, w // 4)
    by = max(1, h // 4)
    dst = np.frombuffer(dst_raw, dtype=np.uint8).reshape(by, bx, 8).copy()
    src = np.frombuffer(src_raw, dtype=np.uint8).reshape(by, bx, 8)
    dst[by0 : by0 + bh, bx0 : bx0 + bw, :] = src[by0 : by0 + bh, bx0 : bx0 + bw, :]
    return dst.tobytes()


def rebuild_tex2d_1024_tl(
    orig_bytes: bytes,
    copy_eye_mouth_from_1024_mips: Optional[List[Tuple[int, int, bytes]]] = None,
) -> Tuple[bytes, List[Tuple[int, int, bytes]]]:
    """Losslessly crop a 2048x2048 12-mip PF_ETC2_RGB Texture2D .uasset to top-left 1024x1024 (11 mips)."""
    t = parse_tex2d_uasset(orig_bytes)
    if (t["sx"], t["sy"], t["num_mips"]) != (2048, 2048, 12):
        raise ValueError(
            f"Unexpected source Texture2D dimensions: {t['sx']}x{t['sy']} mips={t['num_mips']} "
            f"(expected 2048x2048 mips=12)"
        )

    orig_mips = t["mips"]
    new_mips_raw: List[Tuple[int, int, bytes]] = []
    for m in range(11):
        if m <= 8:
            om = orig_mips[m]
            nw, nh = om["w"] // 2, om["h"] // 2
            raw = _crop_etc2_tl_quarter(om["raw"], om["w"], om["h"])
        else:
            # 2x2 and 1x1 padded to 4x4 (8 bytes) matching T_37576_Face_D
            nw, nh = 4, 4
            raw = new_mips_raw[8][2]
        if copy_eye_mouth_from_1024_mips is not None and nw >= 64:
            scale = 1024 // nw
            src_raw = copy_eye_mouth_from_1024_mips[m][2]
            raw = _copy_etc2_rect(raw, src_raw, nw, nh, 120 // scale, 0, max(1, 16 // scale), max(1, 16 // scale))
            raw = _copy_etc2_rect(
                raw, src_raw, nw, nh, 240 // scale, 240 // scale, max(1, 16 // scale), max(1, 16 // scale)
            )
        new_mips_raw.append((nw, nh, raw))

    p_fmt = int(t["p_fmt"])
    cso = int(t["cso"])
    exp_head = bytearray(t["exp"][: p_fmt + 24])
    struct.pack_into("<II", exp_head, int(t["imp_sz_off"]), 1024, 1024)
    struct.pack_into("<II", exp_head, p_fmt - 12, 1024, 1024)
    struct.pack_into("<i", exp_head, p_fmt + 20, 11)

    mip_stream = bytearray()
    cur_exp_pos = len(exp_head)
    for m, (nw, nh, raw) in enumerate(new_mips_raw):
        om = orig_mips[m]
        bulk_sz = len(raw)
        bulk_off = cso + cur_exp_pos + 24
        mip_stream += struct.pack("<i", om["cooked"])
        mip_stream += struct.pack("<iiiq", om["bflags"], bulk_sz, bulk_sz, bulk_off)
        mip_stream += raw
        mip_stream += struct.pack("<iii", nw, nh, 1)
        cur_exp_pos += 24 + bulk_sz + 12

    new_skip = cso + cur_exp_pos + 4
    struct.pack_into("<q", exp_head, p_fmt - 20, new_skip)
    new_exp = bytes(exp_head) + bytes(mip_stream) + t["tail"]

    pkg = bytearray(orig_bytes[: int(t["foff"])])
    struct.pack_into("<Q", pkg, int(t["exp_off"]) + 8, len(new_exp))
    pkg += new_exp

    # Self-validate rebuilt Texture2D
    recheck = parse_tex2d_uasset(bytes(pkg))
    if (recheck["sx"], recheck["sy"], recheck["num_mips"], recheck["skip_off"]) != (1024, 1024, 11, new_skip):
        raise AssertionError("Rebuilt Texture2D header failed post-build validation")
    return bytes(pkg), new_mips_raw


def parse_skeletal_lods(exp: bytes) -> List[Dict[str, object]]:
    """Locate LOD0/LOD1 RenderSections and FStaticMeshVertexBuffer Texcoord offsets inside a SkeletalMesh export."""
    pat_bones = b"".join(struct.pack("<H", i) for i in range(16))
    lods: List[Dict[str, object]] = []
    cur = 0
    while True:
        h = exp.find(pat_bones, cur)
        if h == -1:
            break
        cnt = struct.unpack_from("<I", exp, h - 4)[0]
        pos = h + cnt * 2
        num_sec = struct.unpack_from("<I", exp, pos)[0]
        pos += 4
        secs = []
        for si in range(num_sec):
            pos += 2
            mat_idx, base_idx, num_tris = struct.unpack_from("<HII", exp, pos)
            pos += 10
            mid17 = exp[pos : pos + 17]
            pos += 17
            base_vert = struct.unpack_from("<I", mid17, 9)[0]
            bc = struct.unpack_from("<I", exp, pos)[0]
            pos += 4 + bc * 2
            nv, _ = struct.unpack_from("<Ii", exp, pos)
            pos += 8 + 2 + 20 + 4
            secs.append((si, mat_idx, base_idx, num_tris, base_vert, nv))
        ac = struct.unpack_from("<I", exp, pos)[0]
        pos += 4 + ac * 2
        pos += 4 + 2 + 1
        iesz, icnt = struct.unpack_from("<II", exp, pos)
        pos += 8 + iesz * icnt
        _p_st, _p_nv, p_besz, p_bcnt = struct.unpack_from("<IIII", exp, pos)
        pos += 16 + p_besz * p_bcnt
        pos += 2
        num_uv, sm_nv, full_uv, _hi_tan = struct.unpack_from("<IIII", exp, pos)
        pos += 16
        tesz, tcnt = struct.unpack_from("<II", exp, pos)
        pos += 8 + tesz * tcnt
        _uesz, _ucnt = struct.unpack_from("<II", exp, pos)
        pos += 8
        uv_exp_off = pos
        uvs = (
            np.frombuffer(exp, dtype="<f4" if full_uv else "<f2", count=sm_nv * num_uv * 2, offset=pos)
            .astype(np.float32)
            .reshape(sm_nv, num_uv, 2)
            .copy()
        )
        lods.append({
            "secs": secs,
            "uvs": uvs,
            "uv_exp_off": uv_exp_off,
            "nv": sm_nv,
            "num_uv": num_uv,
            "full_uv": full_uv,
        })
        cur = h + 32
    return lods


def patch_sk_face_uasset(
    orig_bytes: bytes,
    uv_ref_eyes: np.ndarray,
    uv_ref_mouth: np.ndarray,
    expected_nv: int,
    expected_uv_file_offs: Tuple[int, int],
) -> bytes:
    """Fix LOD1 LODMaterialMap (3,3)->(3,4) and remap LOD0/LOD1 Sec[0..5] UVs to 1024x1024 Konami [0..1, 0..1]."""
    names, _imports, exports, _fields = parse_zen_uasset(orig_bytes)
    sk_keys = [k for k in exports if k.startswith("SK_")]
    if len(sk_keys) != 1:
        raise ValueError(f"Expected 1 SkeletalMesh export, found {sk_keys}")
    foff, _css, exp = exports[sk_keys[0]]
    lods = parse_skeletal_lods(exp)
    if len(lods) != 2:
        raise ValueError(f"Expected 2 LODs in {sk_keys[0]}, found {len(lods)}")

    buf = bytearray(orig_bytes)

    # Fix #1: LODInfo[1].LODMaterialMap (3, 3) -> (3, 4)
    lmm_idx = names.index("LODMaterialMap")
    pat = struct.pack("<II", lmm_idx, 0)
    h0 = exp.find(pat)
    h1 = exp.find(pat, h0 + 4) if h0 != -1 else -1
    if h1 == -1:
        raise ValueError(f"Could not find 2nd LODMaterialMap in {sk_keys[0]}")
    cnt = struct.unpack_from("<I", exp, h1 + 33)[0]
    v0, v1 = struct.unpack_from("<ii", exp, h1 + 37)
    lmm_file_off = foff + h1 + 37
    if cnt != 2 or (v0, v1) != (3, 3) or lmm_file_off != 10021:
        raise ValueError(
            f"Unexpected LOD1 LODMaterialMap in {sk_keys[0]}: file_off={lmm_file_off}, cnt={cnt}, vals={(v0, v1)}"
        )
    struct.pack_into("<ii", buf, lmm_file_off, 3, 4)

    # Fix #2: Remap LOD0 & LOD1 Sec[0..5] float16 UVs (Sec[6] hair untouched!)
    tu_min, tu_max = float(uv_ref_eyes[:, 0].min()), float(uv_ref_eyes[:, 0].max())
    tv_min, tv_max = float(uv_ref_eyes[:, 1].min()), float(uv_ref_eyes[:, 1].max())
    tmu_min, tmu_max = float(uv_ref_mouth[:, 0].min()), float(uv_ref_mouth[:, 0].max())
    tmv_min, tmv_max = float(uv_ref_mouth[:, 1].min()), float(uv_ref_mouth[:, 1].max())

    for li, lod in enumerate(lods):
        if lod["full_uv"] != 0 or lod["num_uv"] != 1 or lod["nv"] != expected_nv:
            raise ValueError(
                f"Unexpected LOD{li} vertex buffer in {sk_keys[0]}: "
                f"nv={lod['nv']} (exp {expected_nv}), num_uv={lod['num_uv']}, full_uv={lod['full_uv']}"
            )
        uv_file_off = foff + int(lod["uv_exp_off"])
        if uv_file_off != expected_uv_file_offs[li]:
            raise ValueError(
                f"Unexpected LOD{li} UV file offset in {sk_keys[0]}: "
                f"{uv_file_off} != expected {expected_uv_file_offs[li]}"
            )
        nv = int(lod["nv"])
        uv_arr = (
            np.frombuffer(buf, dtype="<f2", count=nv * 2, offset=uv_file_off)
            .astype(np.float32)
            .reshape(nv, 2)
            .copy()
        )

        # Sec[0..2] (verts 0..2375, face/neck/skull): [0..0.5, 0..0.5] -> [0..1, 0..1]
        uv_arr[0:2376, :] = np.clip(uv_arr[0:2376, :] * 2.0, 0.0, 1.0)

        # Sec[3..4] (verts 2376..2463, eyeballs): affine map -> Konami eye box
        old_e = uv_arr[2376:2464, :]
        u_min, u_max = float(old_e[:, 0].min()), float(old_e[:, 0].max())
        v_min, v_max = float(old_e[:, 1].min()), float(old_e[:, 1].max())
        uv_arr[2376:2464, 0] = tu_min + (old_e[:, 0] - u_min) / (u_max - u_min) * (tu_max - tu_min)
        uv_arr[2376:2464, 1] = tv_min + (old_e[:, 1] - v_min) / (v_max - v_min) * (tv_max - tv_min)

        # Sec[5] (verts 2464..2572, mouth/teeth): affine map -> Konami mouth box
        old_m = uv_arr[2464:2573, :]
        mu_min, mu_max = float(old_m[:, 0].min()), float(old_m[:, 0].max())
        mv_min, mv_max = float(old_m[:, 1].min()), float(old_m[:, 1].max())
        uv_arr[2464:2573, 0] = tmu_min + (old_m[:, 0] - mu_min) / (mu_max - mu_min) * (tmu_max - tmu_min)
        uv_arr[2464:2573, 1] = tmv_min + (old_m[:, 1] - mv_min) / (mv_max - mv_min) * (tmv_max - tmv_min)

        # Sec[6] (verts 2573..nv-1, hair): untouched
        new_f16 = uv_arr.astype("<f2").tobytes()
        assert len(new_f16) == nv * 4
        buf[uv_file_off : uv_file_off + len(new_f16)] = new_f16

    assert len(buf) == len(orig_bytes)
    return bytes(buf)


def build_cr7_face_replacements(container: IoStoreContainer) -> Dict[int, bytes]:
    """Compute all 8 verified CR7 (56322 MU 07-08 & 56323 RM 2012) face asset replacements."""
    # Reference Konami [0..1, 0..1] eye & mouth UV bounds from working SK_37576_Face.uasset
    sk37_bytes = container.read_chunk(f"{REALFACE_PREFIX}/SK_37576_Face.uasset")
    _, _, exp37, _ = parse_zen_uasset(sk37_bytes)
    lod37 = parse_skeletal_lods(exp37["SK_37576_Face"][2])[0]
    uv37_eyes = lod37["uvs"][2376:2464, 0, :].copy()
    uv37_mouth = lod37["uvs"][2464:2573, 0, :].copy()

    replacements: Dict[int, bytes] = {}

    # 1. Six Texture2D assets (lossless 2048->1024 ETC2_RGB top-left crop)
    t_56322_d_idx = container.resolve_entry(f"{REALFACE_PREFIX}/T_56322_Face_D.uasset")
    t_56322_d_new, d22_mips = rebuild_tex2d_1024_tl(container.read_chunk(t_56322_d_idx))
    assert len(t_56322_d_new) == 700351, f"Unexpected T_56322_Face_D size: {len(t_56322_d_new)}"
    replacements[t_56322_d_idx] = t_56322_d_new

    for name, expected_len, copy_em in (
        ("T_56322_Face_N.uasset", 700409, None),
        ("T_56322_Face_SRO.uasset", 700417, None),
        ("T_56323_Face_D.uasset", 700351, d22_mips),
        ("T_56323_Face_N.uasset", 700409, None),
        ("T_56323_Face_SRO.uasset", 700417, None),
    ):
        tidx = container.resolve_entry(f"{REALFACE_PREFIX}/{name}")
        new_blob, _ = rebuild_tex2d_1024_tl(container.read_chunk(tidx), copy_eye_mouth_from_1024_mips=copy_em)
        assert len(new_blob) == expected_len, f"Unexpected {name} size: {len(new_blob)} != {expected_len}"
        replacements[tidx] = new_blob

    # 2. Two SkeletalMesh assets (LOD1 LODMaterialMap (3,3)->(3,4) + LOD0/LOD1 UV remap)
    for name, exp_nv, exp_offs in (
        ("SK_56322_Face.uasset", 10034, (319222, 775694)),
        ("SK_56323_Face.uasset", 7543, (240038, 577470)),
    ):
        tidx = container.resolve_entry(f"{REALFACE_PREFIX}/{name}")
        orig_sk = container.read_chunk(tidx)
        new_sk = patch_sk_face_uasset(orig_sk, uv37_eyes, uv37_mouth, exp_nv, exp_offs)
        assert new_sk != orig_sk, f"Patch produced no changes for {name}"
        replacements[tidx] = new_sk

    assert len(replacements) == 8
    return replacements


def apply_registered_patches(
    apk_path: Path = DEFAULT_APK_PATH,
    out_dir: Path = DEFAULT_OUT_DIR,
) -> Dict[str, object]:
    t0 = time.time()
    container = IoStoreContainer.from_apk(apk_path)
    replacements = build_cr7_face_replacements(container)

    out_utoc = out_dir / "pc3700_mobile_and.utoc"
    out_ucas = out_dir / "pc3700_mobile_and.ucas"
    stats = container.repack(replacements, out_utoc, out_ucas)

    # Full post-repack readback verification across ALL 4,955 chunks!
    repacked = IoStoreContainer.from_files(out_utoc, out_ucas)
    for tidx in range(container.header.entry_count):
        dec = repacked.read_chunk(tidx)
        if tidx in replacements:
            if dec != replacements[tidx]:
                raise AssertionError(f"Modified entry toc[{tidx}] failed readback comparison")
            if not repacked.verify_chunk_hash(tidx, dec):
                raise AssertionError(f"Modified entry toc[{tidx}] failed BLAKE3-160 ChunkHash verification")
        else:
            if dec != container.read_chunk(tidx):
                raise AssertionError(f"Untouched entry toc[{tidx}] diverged after repack")
            if repacked.chunk_metas[tidx] != container.chunk_metas[tidx]:
                raise AssertionError(f"Untouched entry toc[{tidx}] ChunkMeta altered after repack")

    # Verify ContainerHeader (toc[4403], type=10) intact & hash-valid
    ch_indices = [i for i, cid in enumerate(repacked.chunk_ids) if cid[11] == 10]
    assert len(ch_indices) == 1
    assert repacked.verify_chunk_hash(ch_indices[0])

    stats["elapsed_s"] = round(time.time() - t0, 2)
    stats["patched_entries"] = sorted(
        (tidx, container.toc_idx_to_path.get(tidx, ""), len(container.read_chunk(tidx)), len(replacements[tidx]))
        for tidx in replacements
    )
    return stats


# ---------------------------------------------------------------------------
# Isolated Self-Test Suite
# ---------------------------------------------------------------------------

def run_selftest(apk_path: Path, work_dir: Optional[Path] = None) -> None:
    t0 = time.time()
    print(f"[selftest] Loading pc3700_mobile_and from {apk_path} ...")
    orig = IoStoreContainer.from_apk(apk_path)
    orig_utoc_sha = hashlib.sha256(orig.utoc_bytes).hexdigest()
    orig_ucas_sha = hashlib.sha256(orig.ucas_bytes).hexdigest()
    print(
        f"[selftest] Parsed OK: entries={orig.header.entry_count}, blocks={orig.header.compressed_block_count}, "
        f"mounted_files={len(orig.path_to_toc_idx)}, has_metas={orig.has_chunk_metas}, "
        f"methods={orig.compression_methods}"
    )

    if work_dir is None:
        tmp_ctx = tempfile.TemporaryDirectory(prefix="pc3700_selftest_")
        base_dir = Path(tmp_ctx.name)
    else:
        tmp_ctx = None
        base_dir = work_dir
        base_dir.mkdir(parents=True, exist_ok=True)

    try:
        # Test 1: No-op lossless round-trip (must be bit-for-bit identical on BOTH .utoc and .ucas,
        # AND every single one of 4,955 chunks must decompress byte-identically!)
        t1 = time.time()
        noop_utoc = base_dir / "noop_pc3700_mobile_and.utoc"
        noop_ucas = base_dir / "noop_pc3700_mobile_and.ucas"
        stats_noop = orig.repack({}, noop_utoc, noop_ucas)
        assert stats_noop["utoc_sha256"] == orig_utoc_sha, (
            f"No-op utoc SHA mismatch: {stats_noop['utoc_sha256']} != {orig_utoc_sha}"
        )
        assert stats_noop["ucas_sha256"] == orig_ucas_sha, (
            f"No-op ucas SHA mismatch: {stats_noop['ucas_sha256']} != {orig_ucas_sha}"
        )

        re_noop = IoStoreContainer.from_files(noop_utoc, noop_ucas)
        assert re_noop.header.entry_count == orig.header.entry_count
        assert re_noop.header.compressed_block_count == orig.header.compressed_block_count
        for i in range(orig.header.entry_count):
            b_orig = orig.read_chunk(i)
            b_new = re_noop.read_chunk(i)
            if b_orig != b_new:
                raise AssertionError(f"No-op chunk {i} mismatch: len {len(b_orig)} vs {len(b_new)}")
        print(
            f"[selftest] PASS 1/3 No-op round-trip: bit-for-bit identical utoc+ucas AND "
            f"{orig.header.entry_count}/{orig.header.entry_count} chunks byte-identical ({time.time()-t1:.2f}s)"
        )

        # Test 2: Synthetic multi-entry replacement covering:
        #   (a) same-size binary edit on SK_56322_Face.uasset
        #   (b) size-increasing replacement (+131,072B = +2 blocks) on SK_56323_Face.uasset
        #   (c) size-shrinking replacement (tiny 128B uncompressible random-ish payload -> exercises block shrink & method=0 fallback)
        t2 = time.time()
        idx_56322 = orig.resolve_entry("SK_56322_Face.uasset")
        idx_56323 = orig.resolve_entry("SK_56323_Face.uasset")
        idx_tiny = 0

        orig_56322 = orig.read_chunk(idx_56322)
        orig_56323 = orig.read_chunk(idx_56323)
        assert orig.verify_chunk_hash(idx_56322, orig_56322), "Original SK_56322_Face hash failed!"
        assert orig.verify_chunk_hash(idx_56323, orig_56323), "Original SK_56323_Face hash failed!"

        mod_56322 = bytearray(orig_56322)
        mod_56322[-1] ^= 0xFF
        mod_56323 = orig_56323 + (b"\xAB\xCD\xEF\x01" * 32768)  # +131,072 bytes (+2 blocks)
        # Pseudo-random incompressible 128-byte payload to verify uncompressed block fallback
        mod_tiny = hashlib.sha512(b"selftest-0").digest() + hashlib.sha512(b"selftest-1").digest()

        repl_map = {
            idx_56322: bytes(mod_56322),
            idx_56323: mod_56323,
            idx_tiny: mod_tiny,
        }
        mod_utoc = base_dir / "mod_pc3700_mobile_and.utoc"
        mod_ucas = base_dir / "mod_pc3700_mobile_and.ucas"
        stats_mod = orig.repack(repl_map, mod_utoc, mod_ucas)

        re_mod = IoStoreContainer.from_files(mod_utoc, mod_ucas)
        # Entry 0 shrank from 2 blocks to 1 block (-1), 56322 kept same blocks (0), 56323 grew +2 blocks -> net +1 block
        expected_blk_delta = (
            ((len(mod_tiny) + 65535) // 65536 - (orig.offset_lengths[idx_tiny][1] + 65535) // 65536)
            + ((len(mod_56322) + 65535) // 65536 - (orig.offset_lengths[idx_56322][1] + 65535) // 65536)
            + ((len(mod_56323) + 65535) // 65536 - (orig.offset_lengths[idx_56323][1] + 65535) // 65536)
        )
        assert re_mod.header.compressed_block_count == orig.header.compressed_block_count + expected_blk_delta, (
            f"Block count mismatch: {re_mod.header.compressed_block_count} != "
            f"{orig.header.compressed_block_count + expected_blk_delta}"
        )

        # Verify ALL 4,955 entries after block-shifting mutation!
        for i in range(orig.header.entry_count):
            dec = re_mod.read_chunk(i)
            if i in repl_map:
                assert dec == repl_map[i], f"Modified chunk {i} readback mismatch"
                assert re_mod.verify_chunk_hash(i, dec), f"Modified chunk {i} BLAKE3-160 hash mismatch"
            else:
                assert dec == orig.read_chunk(i), f"Untouched chunk {i} corrupted after shift!"
                assert re_mod.chunk_metas[i] == orig.chunk_metas[i], f"Untouched chunk {i} meta altered!"

        # Verify uncompressed fallback on tiny incompressible payload set meta flag 0x00 and block method 0
        tiny_blk_idx, _ = re_mod.chunk_block_range(idx_tiny)
        assert re_mod.blocks[tiny_blk_idx].compression_method == 0, "Expected method=0 fallback on incompressible block"
        assert (re_mod.chunk_metas[idx_tiny][32] & META_FLAG_COMPRESSED) == 0, "Expected uncompressed meta flag"
        assert (re_mod.chunk_metas[idx_56322][32] & META_FLAG_COMPRESSED) == META_FLAG_COMPRESSED
        assert (re_mod.chunk_metas[idx_56323][32] & META_FLAG_COMPRESSED) == META_FLAG_COMPRESSED

        # Verify physical 16-byte alignment across every block and EOF
        for bi, blk in enumerate(re_mod.blocks):
            assert blk.offset % UCAS_BLOCK_ALIGN == 0, f"Block {bi} offset {blk.offset} not 16B-aligned"
        assert len(re_mod.ucas_bytes) % UCAS_BLOCK_ALIGN == 0, "Output .ucas EOF not 16B-aligned"

        print(
            f"[selftest] PASS 2/3 Synthetic replace (same-size + grow + shrink/uncomp): "
            f"blocks {orig.header.compressed_block_count}->{re_mod.header.compressed_block_count}, "
            f"all {orig.header.entry_count} chunks & BLAKE3-160 metas verified ({time.time()-t2:.2f}s)"
        )

        # Test 3: Verify ContainerHeader (Entry 4403, type=10) survived shift intact & hash-valid
        ch_indices = [i for i, cid in enumerate(re_mod.chunk_ids) if cid[11] == 10]
        assert len(ch_indices) == 1
        ch_idx = ch_indices[0]
        ch_bytes = re_mod.read_chunk(ch_idx)
        assert ch_bytes == orig.read_chunk(ch_idx)
        assert re_mod.verify_chunk_hash(ch_idx, ch_bytes)
        print(
            f"[selftest] PASS 3/3 ContainerHeader (toc[{ch_idx}], {len(ch_bytes):,}B) intact & BLAKE3-160 valid"
        )
        print(f"[selftest] ALL CHECKS PASSED in {time.time()-t0:.2f}s.")
    finally:
        if tmp_ctx is not None:
            tmp_ctx.cleanup()
        else:
            for fn in (
                "noop_pc3700_mobile_and.utoc",
                "noop_pc3700_mobile_and.ucas",
                "mod_pc3700_mobile_and.utoc",
                "mod_pc3700_mobile_and.ucas",
            ):
                p = base_dir / fn
                if p.exists():
                    p.unlink()


def main() -> int:
    parser = argparse.ArgumentParser(description="UE 4.27 IoStore v2 repacker & face-asset patcher for pc3700")
    parser.add_argument("--apk", type=Path, default=DEFAULT_APK_PATH, help="Source APK containing pc3700_mobile_and")
    parser.add_argument("--out-dir", type=Path, default=DEFAULT_OUT_DIR, help="Output directory for patched utoc/ucas")
    parser.add_argument("--selftest", action="store_true", help="Run isolated round-trip & mutation self-tests")
    parser.add_argument("--selftest-dir", type=Path, default=None, help="Optional scratch directory for self-test")
    args = parser.parse_args()

    if args.selftest:
        run_selftest(args.apk, args.selftest_dir)
        return 0

    stats = apply_registered_patches(args.apk, args.out_dir)
    print(f"[patch_pc3700_faces] Patched successfully: {stats}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
