# -*- coding: utf-8 -*-
"""压缩包处理（.zip / .tar / .tar.gz / .tgz）。

只解压包内的 ``.vpk`` 文件，其余内容一律丢弃；解压目标放在**冷库盘**的临时目录，
不会占用系统盘。解压过程本身就是完整性校验：

* zip：读成员时 zlib 会校验 CRC，损坏会抛 ``BadZipFile``；
* tar.gz：gzip 的 CRC 在读到流末尾时校验，``tarfile`` 读完即验证。

因此"解压成功"等价于"压缩包没有传输损坏"。
"""

from __future__ import annotations

import shutil
import tarfile
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

CHUNK = 1024 * 1024


@dataclass
class ArchiveResult:
    vpks: list[Path] = field(default_factory=list)
    total_bytes: int = 0
    error: str = ""
    kind: str = ""
    member_count: int = 0

    @property
    def ok(self) -> bool:
        return not self.error


def archive_kind(name: str) -> str:
    low = str(name or "").lower()
    if low.endswith(".zip"):
        return "zip"
    if low.endswith(".tar.gz") or low.endswith(".tgz"):
        return "tgz"
    if low.endswith(".tar"):
        return "tar"
    return ""


def is_archive(name: str) -> bool:
    return bool(archive_kind(name))


def _safe_member_name(raw: str) -> str:
    parts = [p for p in str(raw or "").replace("\\", "/").split("/") if p]
    if not parts:
        return ""
    # 忽略 macOS 打包附带的 __MACOSX/._xxx.vpk 资源分叉元数据文件
    if "__MACOSX" in parts:
        return ""
    base = parts[-1].strip()
    if not base or base.startswith("."):
        return ""
    if not base.lower().endswith(".vpk"):
        return ""
    return "".join(c for c in base if c.isalnum() or c in "-_. ").strip()


def _unique_dest(dest_dir: Path, name: str, used: set[str]) -> Path:
    stem, suffix = Path(name).stem, Path(name).suffix
    candidate = name
    idx = 2
    while candidate.lower() in used or (dest_dir / candidate).exists():
        candidate = f"{stem}_{idx}{suffix}"
        idx += 1
    used.add(candidate.lower())
    return dest_dir / candidate


def estimate_uncompressed_bytes(path: Path, kind: str) -> int:
    """尽量在不全部解压的前提下估算解压后体积（用于剩余空间预检）。"""
    try:
        if kind == "zip":
            with zipfile.ZipFile(path) as zf:
                return sum(
                    info.file_size for info in zf.infolist() if _safe_member_name(info.filename)
                )
        size = path.stat().st_size
        return size * 3
    except Exception:
        try:
            return path.stat().st_size * 3
        except OSError:
            return 0


def extract_vpks(archive: Path, dest_dir: Path, hard_limit_bytes: int = 0) -> ArchiveResult:
    """把压缩包里的 .vpk 解到 dest_dir，返回解出来的文件列表。

    ``hard_limit_bytes`` > 0 时，解压写入超过该字节数立即中止并清理，
    避免空间预估失误把冷库盘写满。
    """
    archive = Path(archive)
    dest_dir = Path(dest_dir)
    dest_dir.mkdir(parents=True, exist_ok=True)
    kind = archive_kind(archive.name)
    if not kind:
        return ArchiveResult(error=f"不支持的压缩格式: {archive.name}", kind="")

    used: set[str] = set()
    written = 0

    def _copy(src, target: Path) -> bool:
        nonlocal written
        try:
            with src, target.open("wb") as out:
                while True:
                    chunk = src.read(CHUNK)
                    if not chunk:
                        break
                    out.write(chunk)
                    written += len(chunk)
                    if hard_limit_bytes > 0 and written > hard_limit_bytes:
                        raise RuntimeError("解压体积超过安全上限，已中止")
            return True
        except Exception:
            try:
                target.unlink(missing_ok=True)
            except OSError:
                pass
            raise

    try:
        if kind == "zip":
            with zipfile.ZipFile(archive) as zf:
                members = [
                    info
                    for info in zf.infolist()
                    if not info.is_dir() and _safe_member_name(info.filename)
                ]
                result = ArchiveResult(kind=kind, member_count=len(members))
                for info in members:
                    name = _safe_member_name(info.filename)
                    target = _unique_dest(dest_dir, name, used)
                    _copy(zf.open(info), target)
                    result.vpks.append(target)
                    result.total_bytes += target.stat().st_size
                return result

        # tar / tgz：流式读取单遍完成解压；读完即完成 gzip CRC 校验
        result = ArchiveResult(kind=kind)
        with tarfile.open(archive, "r|*") as tf:
            for member in tf:
                if not member.isfile():
                    continue
                name = _safe_member_name(member.name)
                if not name:
                    continue
                result.member_count += 1
                fh = tf.extractfile(member)
                if fh is None:
                    continue
                target = _unique_dest(dest_dir, name, used)
                _copy(fh, target)
                result.vpks.append(target)
                result.total_bytes += target.stat().st_size
        return result

    except RuntimeError as exc:
        shutil.rmtree(dest_dir, ignore_errors=True)
        return ArchiveResult(error=f"{exc}", kind=kind)
    except (zipfile.BadZipFile, tarfile.TarError, EOFError, OSError) as exc:
        shutil.rmtree(dest_dir, ignore_errors=True)
        return ArchiveResult(error=f"压缩包损坏或上传不完整: {exc}", kind=kind)
    except Exception as exc:  # pragma: no cover - 兜底
        shutil.rmtree(dest_dir, ignore_errors=True)
        return ArchiveResult(error=f"解压失败: {exc}", kind=kind)
