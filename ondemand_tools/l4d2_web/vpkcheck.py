# -*- coding: utf-8 -*-
"""VPK 结构完整性校验。

目的：在上传中断、磁盘写满、文件被截断的情况下，**不要**把残件收纳进冷库。
只读文件头部和目录树（几 KB ~ 几百 KB），不读数据区，所以对大图也很便宜。

能识别的问题：

* 文件头签名/版本不对；
* 文件长度小于「头部 + 目录树」；
* 目录树被截断（解析越界）；
* 内嵌数据（archive_index = 0x7FFF）的 ``offset + length`` 超出文件长度；
* 多分卷 VPK（``*_dir.vpk`` + ``*_000.vpk``）缺少配套分卷，或某个分卷长度不足。

注意：VPK 目录树里虽然有 CRC32，但校验 CRC 必须完整读完数据区（2GB 图要读 2GB），
这里刻意不做，靠长度边界已经能精确抓到"传输中断"这一类残损。
"""

from __future__ import annotations

import re
import struct
from dataclasses import dataclass, field
from pathlib import Path

VPK_SIGNATURE = 0x55AA1234
HEADER_SIZE_V1 = 12
HEADER_SIZE_V2 = 28
DIR_ARCHIVE = 0x7FFF
_PART_RE = re.compile(r"^(.+)_(\d{3})\.vpk$", re.IGNORECASE)


@dataclass
class VpkCheck:
    ok: bool
    reason: str = ""
    size: int = 0
    entry_count: int = 0
    note: str = ""
    missing_parts: list[str] = field(default_factory=list)
    short_parts: list[str] = field(default_factory=list)

    def describe(self) -> str:
        if self.ok:
            if self.note:
                return f"{self.note}（{self.size / 1048576.0:.1f} MB）"
            return f"结构校验通过（{self.entry_count} 个条目，{self.size / 1048576.0:.1f} MB）"
        return f"结构校验失败：{self.reason}"


class _TreeTruncated(Exception):
    pass


def _read_cstr(tree: bytes, pos: int) -> tuple[str, int]:
    end = tree.find(b"\x00", pos)
    if end < 0:
        raise _TreeTruncated("目录树缺少字符串结束符")
    return tree[pos:end].decode("utf-8", errors="replace"), end + 1


def parse_tree(tree: bytes) -> list[tuple[str, str, str, int, int, int, int]]:
    """解析 VPK 目录树，返回 [(ext, dir, name, archive_index, offset, length, preload)]。"""
    entries: list[tuple[str, str, str, int, int, int, int]] = []
    pos = 0
    tlen = len(tree)
    while pos < tlen:
        ext, pos = _read_cstr(tree, pos)
        if not ext:
            break
        while True:
            directory, pos = _read_cstr(tree, pos)
            if not directory:
                break
            while True:
                name, pos = _read_cstr(tree, pos)
                if not name:
                    break
                if pos + 18 > tlen:
                    raise _TreeTruncated("目录树条目被截断")
                _crc, preload, arch, off, length, term = struct.unpack_from("<IHHIIH", tree, pos)
                pos += 18
                if term != 0xFFFF:
                    raise _TreeTruncated("目录树条目结束标记异常")
                if preload:
                    if pos + preload > tlen:
                        raise _TreeTruncated("目录树 preload 数据被截断")
                    pos += preload
                entries.append((ext.lower(), directory.lower(), name.lower(), arch, off, length, preload))
    return entries


def _part_candidates(path: Path, arch: int) -> list[Path]:
    stem = path.stem
    base = stem[:-4] if stem.lower().endswith("_dir") else stem
    return [
        path.parent / f"{base}_{arch:03d}.vpk",
        path.parent / f"{stem}_{arch:03d}.vpk",
    ]


def _find_parent_dir_vpk(part_path: Path) -> Path | None:
    """若 part_path 形如 foo_000.vpk，查找同目录下对应的 foo_dir.vpk 或 foo.vpk。"""
    m = _PART_RE.match(part_path.name)
    if not m:
        return None
    base = m.group(1)
    for cand in (
        part_path.parent / f"{base}_dir.vpk",
        part_path.parent / f"{base}.vpk",
    ):
        if cand != part_path and cand.is_file() and looks_like_vpk(cand):
            return cand
    return None


def validate_vpk(path: Path, _from_part: bool = False) -> VpkCheck:
    path = Path(path)
    try:
        file_size = path.stat().st_size
    except OSError as exc:
        return VpkCheck(ok=False, reason=f"无法读取文件: {exc}")

    # 若当前是 *_000.vpk 数据分卷（本身无 VPK 文件头），委托给对应的 *_dir.vpk 校验其长度边界
    if not _from_part and not looks_like_vpk(path):
        dir_vpk = _find_parent_dir_vpk(path)
        if dir_vpk is not None:
            parent_res = validate_vpk(dir_vpk, _from_part=True)
            if parent_res.ok:
                return VpkCheck(
                    ok=True,
                    size=file_size,
                    note=f"多分卷数据包校验通过（归属 {dir_vpk.name}）",
                )
            return VpkCheck(ok=False, reason=parent_res.reason, size=file_size)

    if file_size < HEADER_SIZE_V1:
        return VpkCheck(ok=False, reason=f"文件过小（{file_size} 字节）", size=file_size)

    try:
        with path.open("rb") as fh:
            header = fh.read(HEADER_SIZE_V2)
            if len(header) < HEADER_SIZE_V1:
                return VpkCheck(ok=False, reason="文件头不完整", size=file_size)
            sig, version, tree_size = struct.unpack_from("<III", header, 0)
            if sig != VPK_SIGNATURE:
                return VpkCheck(ok=False, reason="不是 VPK 文件（签名不匹配）", size=file_size)
            if version not in (1, 2):
                return VpkCheck(ok=False, reason=f"不支持的 VPK 版本 {version}", size=file_size)

            data_section_size = 0
            if version == 2:
                if len(header) < HEADER_SIZE_V2:
                    return VpkCheck(ok=False, reason="VPK v2 文件头不完整", size=file_size)
                data_section_size = struct.unpack_from("<I", header, 12)[0]
                header_size = HEADER_SIZE_V2
            else:
                header_size = HEADER_SIZE_V1

            if tree_size == 0:
                return VpkCheck(ok=False, reason="目录树长度为 0", size=file_size)

            tree_start = header_size
            tree_end = tree_start + tree_size
            if file_size < tree_end:
                return VpkCheck(
                    ok=False,
                    reason=f"文件长度不足，缺少目录树尾部（需要 {tree_end} 字节，实际 {file_size} 字节）",
                    size=file_size,
                )

            fh.seek(tree_start)
            tree = fh.read(tree_size)
            if len(tree) != tree_size:
                return VpkCheck(ok=False, reason="目录树读取不完整", size=file_size)

            entries = parse_tree(tree)
            if not entries:
                return VpkCheck(ok=False, reason="目录树为空，没有任何文件条目", size=file_size)

            # 内嵌数据必须落在文件长度之内
            embedded_end = 0
            per_archive_max: dict[int, int] = {}
            for _ext, _dir, _name, arch, off, length, preload in entries:
                if length <= 0:
                    continue
                if arch == DIR_ARCHIVE:
                    embedded_end = max(embedded_end, off + length)
                else:
                    per_archive_max[arch] = max(per_archive_max.get(arch, 0), off + length)

            if version == 1:
                need = tree_end + embedded_end
                if file_size < need:
                    return VpkCheck(
                        ok=False,
                        reason=(
                            f"文件被截断：内嵌数据需到 {need} 字节，实际只有 {file_size} 字节"
                            f"（约缺 {(need - file_size) / 1048576.0:.1f} MB）"
                        ),
                        size=file_size,
                    )
            else:
                need = tree_end + data_section_size
                if file_size < need:
                    return VpkCheck(
                        ok=False,
                        reason=(
                            f"文件被截断：头部声明数据区共 {data_section_size} 字节，"
                            f"需要 {need} 字节，实际只有 {file_size} 字节"
                        ),
                        size=file_size,
                    )
                if embedded_end and embedded_end > data_section_size:
                    return VpkCheck(
                        ok=False,
                        reason="目录树偏移量与头部声明的数据区大小矛盾",
                        size=file_size,
                    )

        # 多分卷：逐个确认配套分卷存在且长度足够
        missing: list[str] = []
        short: list[str] = []
        for arch, need_bytes in sorted(per_archive_max.items()):
            candidates = _part_candidates(path, arch)
            part = next((p for p in candidates if p.is_file()), None)
            if part is None:
                missing.append(candidates[0].name)
                continue
            try:
                part_size = part.stat().st_size
            except OSError:
                short.append(part.name)
                continue
            if part_size < need_bytes:
                short.append(f"{part.name}（需 {need_bytes} 字节，实际 {part_size} 字节）")

        if missing or short:
            bits = []
            if missing:
                bits.append("缺少分卷 " + ", ".join(missing))
            if short:
                bits.append("分卷不完整 " + ", ".join(short))
            return VpkCheck(
                ok=False,
                reason="；".join(bits),
                size=file_size,
                entry_count=len(entries),
                missing_parts=missing,
                short_parts=short,
            )

    except _TreeTruncated as exc:
        return VpkCheck(ok=False, reason=f"目录树损坏：{exc}", size=file_size)
    except OSError as exc:
        return VpkCheck(ok=False, reason=f"读取失败：{exc}", size=file_size)
    except struct.error as exc:
        return VpkCheck(ok=False, reason=f"文件结构无法解析：{exc}", size=file_size)

    return VpkCheck(ok=True, size=file_size, entry_count=len(entries))


def looks_like_vpk(path: Path) -> bool:
    """只看魔数，用于快速排除误判（不替代完整校验）。"""
    try:
        with Path(path).open("rb") as fh:
            head = fh.read(4)
        return len(head) == 4 and struct.unpack("<I", head)[0] == VPK_SIGNATURE
    except OSError:
        return False
