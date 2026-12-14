# -*- coding: utf-8 -*-
"""addons/ 新图自动收纳。

判定流程（按顺序，任何一步不过就绝不动文件）::

    发现候选文件（.vpk / .zip / .tgz / .tar.gz）
      → 1. 文件名不是临时/隐藏文件，且属于可收纳的目标（压缩包或地图 VPK，自动忽略无关 mod VPK）
      → 2. 大小连续静止 >= ingest_settle_seconds（默认 60 秒）
      → 3. 没有被任何进程打开（sftp/sshd 还持有句柄就跳过）
      → 4. 结构校验（VPK 头部+目录树+分卷长度；压缩包解压时校验 CRC）
      → 5. 通过 → 移入 <冷库>/_manual_cache/；不通过 → 移入 <冷库>/_quarantine/

改进点（v2.1.1）：
- 巡检时仅对“待收纳地图包/压缩包”做静默与句柄检查，不再被 addons/ 下游戏本体加载的
  无关 mod VPK（srcds 长期持有其 fd）连带卡死；
- 改为按单个文件独立判定就绪（单个文件静止达标且无进程占用即触发收纳），互不阻塞；
- 状态变化时输出精简的排查日志（记录卡在哪一步或被哪个进程占用，不刷屏）。
"""

from __future__ import annotations

import contextvars
import os
import shutil
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from . import archives, vpkcheck
from .config import RuntimeConfig
from .disk import free_bytes
from .events import EventHub
from .oplog import OpLog
from .tasks import TaskRunner

TEMP_SUFFIXES = (".part", ".tmp", ".temp", ".filepart", ".crdownload", ".partial", ".download")
TMP_EXTRACT_DIR = "_tmp_extract"
QUARANTINE_DIR = "_quarantine"
ARCHIVE_KEEP_DIR = "_archives"


@dataclass
class IngestSummary:
    moved: list[str] = field(default_factory=list)
    quarantined: list[str] = field(default_factory=list)
    archives: list[str] = field(default_factory=list)
    extracted: list[str] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)
    bytes_moved: int = 0
    fallback_names: dict[str, str] = field(default_factory=dict)

    @property
    def changed(self) -> bool:
        return bool(self.moved or self.extracted)


def is_temp_name(name: str) -> bool:
    low = str(name or "").lower()
    if not low:
        return True
    if low.startswith((".", "~")):
        return True
    return low.endswith(TEMP_SUFFIXES)


def find_file_holder(path: Path) -> str:
    """检查文件当前是否被某个进程持有（Linux 读 /proc/*/fd）。

    返回占用进程描述（如 ``sftp-server(pid=1234)``），未被占用返回空字符串。
    """
    if os.name == "nt":
        return ""
    try:
        target = os.path.realpath(str(path))
    except OSError:
        return ""
    proc_root = "/proc"
    if not os.path.isdir(proc_root):
        return ""
    for pid in os.listdir(proc_root):
        if not pid.isdigit():
            continue
        fd_dir = os.path.join(proc_root, pid, "fd")
        try:
            fds = os.listdir(fd_dir)
        except OSError:
            continue
        for fd in fds:
            try:
                if os.readlink(os.path.join(fd_dir, fd)) == target:
                    comm = ""
                    try:
                        comm = Path(proc_root, pid, "comm").read_text(encoding="utf-8", errors="replace").strip()
                    except OSError:
                        pass
                    return f"{comm or 'proc'}(pid={pid})"
            except OSError:
                continue
    return ""


def is_file_open(path: Path) -> bool:
    """判断文件当前是否被某个进程持有。"""
    return bool(find_file_holder(path))


class IngestService:
    def __init__(
        self,
        cfg: RuntimeConfig,
        hub: EventHub,
        oplog: OpLog,
        tasks: TaskRunner,
        sync_mod,
    ) -> None:
        self.cfg = cfg
        self.hub = hub
        self.oplog = oplog
        self.tasks = tasks
        self.sync = sync_mod
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._watch_loop, daemon=True)
        self._last_sizes: dict[str, tuple[int, float]] = {}
        self._logged_wait_state: dict[str, str] = {}
        # 由 WebApi 注入：阶段变化时刷新磁盘/冷库事件（收纳中途就能看到变化）
        self.on_stage = None

    # ---- 进度上报 ----------------------------------------------------
    def _emit_stage(self, stage: str, payload: dict | None = None) -> None:
        data = {"stage": stage, "trigger": getattr(self, "_current_trigger", "")}
        data.update(payload or {})
        try:
            self.hub.push_event("ingest_progress", data)
        except Exception:  # pragma: no cover
            pass
        if self.on_stage:
            try:
                self.on_stage(stage, data)
            except Exception:  # pragma: no cover
                pass

    # ---- 生命周期 ----------------------------------------------------
    def start(self) -> None:
        if not self._thread.is_alive():
            self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    # ---- 候选扫描 ----------------------------------------------------
    @property
    def addons_dir(self) -> Path | None:
        srv = self.cfg.left4dead2_dir
        if not srv:
            return None
        d = Path(srv) / "addons"
        return d if d.is_dir() else None

    def _candidate_files(self) -> list[Path]:
        addons = self.addons_dir
        if not addons:
            return []
        found: list[Path] = []
        try:
            with os.scandir(addons) as it:
                for entry in it:
                    if not entry.is_file(follow_symlinks=False):
                        continue
                    name = entry.name
                    if is_temp_name(name):
                        continue
                    low = name.lower()
                    if low.endswith(".vpk"):
                        found.append(Path(entry.path))
                    elif self.cfg.cfg.get("ingest_accept_archives", True) and archives.is_archive(low):
                        found.append(Path(entry.path))
        except OSError:
            return []
        return sorted(found, key=lambda p: p.name.lower())

    def pending_vpks(self) -> list[Path]:
        """addons/ 根目录下尚未收纳的地图包（含配套分卷）。"""
        candidates = [p for p in self._candidate_files() if p.suffix.lower() == ".vpk"]
        if not candidates:
            return []

        infos = []
        map_stems: set[str] = set()
        for f in candidates:
            try:
                info = self.sync.inspect_vpk(f, "manual_addons")
                infos.append((f, info))
                if self.sync.is_manual_map_vpk(info):
                    stem = self.sync.normalize_title_for_match(f.stem)
                    if len(stem) >= 3:
                        map_stems.add(stem)
            except Exception:
                continue

        lib = self.cfg.library_root
        if lib:
            manual_cache = Path(lib) / "_manual_cache"
            if manual_cache.is_dir():
                for existing in manual_cache.glob("*.vpk"):
                    stem = self.sync.normalize_title_for_match(existing.stem)
                    if len(stem) >= 3:
                        map_stems.add(stem)

        result: list[Path] = []
        for f, info in infos:
            if self.sync.is_manual_map_vpk(info):
                result.append(f)
                continue
            stem = self.sync.normalize_title_for_match(f.stem)
            if stem and any(
                stem == ms or (len(ms) >= 4 and (stem.startswith(ms) or ms.startswith(stem)))
                for ms in map_stems
            ):
                result.append(f)
                continue
            if info.size >= 15 * 1024 * 1024:
                result.append(f)
        return result

    def pending_archives(self) -> list[Path]:
        return [p for p in self._candidate_files() if archives.is_archive(p.name)]

    def pending_names(self) -> list[str]:
        return [p.name for p in self.pending_vpks()] + [p.name for p in self.pending_archives()]

    def _actionable_files(self) -> list[Path]:
        """仅返回真正需要收纳的目标（压缩包 + 地图类 VPK），排除无关 mod VPK。"""
        seen: set[str] = set()
        items: list[Path] = []
        for f in self.pending_archives() + self.pending_vpks():
            if f.name not in seen:
                seen.add(f.name)
                items.append(f)
        return items

    # ---- 后台监听 ----------------------------------------------------
    def _watch_loop(self) -> None:
        """每 scan_interval 秒扫一次 addons/，目录为空时只是一次 scandir。"""
        while not self._stop.wait(max(3.0, self.cfg.scan_interval)):
            try:
                self._watch_tick()
            except Exception as exc:  # pragma: no cover - 守护线程不能死
                try:
                    self.hub.push_log(f"[WARN] 自动收纳巡检异常: {exc}")
                except Exception:
                    pass

    def _log_wait_once(self, filename: str, state_key: str, text: str) -> None:
        if self._logged_wait_state.get(filename) != state_key:
            self._logged_wait_state[filename] = state_key
            self.hub.push_log(text)

    def _watch_tick(self) -> None:
        if not bool(self.cfg.cfg.get("auto_ingest_addons", True)):
            self._last_sizes.clear()
            self._logged_wait_state.clear()
            return
        if self.tasks.is_busy():
            return

        # 第一步：微秒级 scandir，无候选文件直接返回（零 CPU/IO 开销）
        if not self._candidate_files():
            self._last_sizes.clear()
            self._logged_wait_state.clear()
            return

        # 第二步：过滤出真正的压缩包与地图 VPK（跳过 srcds 挂载的无关 mod VPK）
        actionable = self._actionable_files()
        if not actionable:
            self._last_sizes.clear()
            self._logged_wait_state.clear()
            return

        now = time.time()
        settle = self.cfg.settle_seconds
        snapshot: dict[str, tuple[int, float]] = {}
        ready_files: list[Path] = []

        for f in actionable:
            try:
                size = f.stat().st_size
            except OSError:
                continue
            prev = self._last_sizes.get(f.name)
            if prev is None or prev[0] != size:
                snapshot[f.name] = (size, now)
                self._log_wait_once(
                    f.name,
                    f"growing:{size}",
                    f"[自动收纳] 检测到新文件 {f.name}（{size / 1048576.0:.1f} MB），等待传输静止 {int(settle)} 秒...",
                )
                continue

            snapshot[f.name] = prev
            elapsed = now - prev[1]
            if elapsed < settle:
                continue

            holder = find_file_holder(f)
            if holder:
                self._log_wait_once(
                    f.name,
                    f"open:{holder}",
                    f"[自动收纳] {f.name} 大小已静止，但仍被进程 {holder} 占用，暂缓收纳...",
                )
                continue

            ready_files.append(f)

        self._last_sizes = snapshot
        # 清理已消失文件的日志去重记录
        active_names = {f.name for f in actionable}
        for k in list(self._logged_wait_state.keys()):
            if k not in active_names:
                self._logged_wait_state.pop(k, None)

        if not ready_files:
            return

        for f in ready_files:
            self._last_sizes.pop(f.name, None)
            self._logged_wait_state.pop(f.name, None)

        names_preview = ", ".join(f.name for f in ready_files[:3])
        if len(ready_files) > 3:
            names_preview += f" 等 {len(ready_files)} 个文件"
        self.hub.push_log(
            f"[自动收纳] {names_preview} 已静止 {int(settle)} 秒且无人占用，开始收纳..."
        )
        self.start_ingest(trigger="自动收纳")

    # ---- 收纳 --------------------------------------------------------
    def start_ingest(self, trigger: str = "手动收纳") -> dict:
        if not self.tasks.reserve("ingest"):
            return {"ok": False, "error": "当前有后台任务正在运行，请稍候"}
        self._current_trigger = trigger
        self._emit_stage("queued", {"message": f"{trigger}：已开始，正在扫描 addons/ ..."})
        threading.Thread(target=contextvars.copy_context().run, args=(self._worker, trigger), daemon=True).start()
        return {"ok": True, "started": True}

    def _worker(self, trigger: str) -> None:
        summary = IngestSummary()
        try:
            summary = self.collect(trigger)
        except Exception as exc:
            self.hub.push_log(f"[ERROR] 收纳失败: {exc}")
            self._emit_stage("error", {"message": str(exc)})
        finally:
            self._emit_stage("indexing", {
                "message": "文件已移动，正在重建索引（这一步最慢，通常 5~20 秒）",
                "moved": len(summary.moved),
                "quarantined": len(summary.quarantined),
                "extracted": len(summary.extracted),
            })
            if self.tasks.is_busy():
                try:
                    self.tasks.run_sync_reserved(
                        ["--no-download"],
                        "ingest",
                        on_success=lambda: self._after_success(trigger, summary.fallback_names),
                    )
                except Exception as exc:  # pragma: no cover
                    self.hub.push_log(f"[ERROR] 索引重建启动失败: {exc}")
                    self.tasks.release()

    def _after_success(self, trigger: str, fallback_names: dict[str, str]) -> None:
        try:
            from . import phrases

            srv = self.cfg.left4dead2_dir
            camps = self.list_campaigns_for_phrases()
            phrases.sync_missing_mission_phrases(
                srv, camps, self.oplog, fallback_names, getattr(self, "translations", None)
            )
        except Exception as exc:  # pragma: no cover
            self.hub.push_log(f"[WARN] 翻译同步失败: {exc}")
        try:
            from .tasks import try_reload_srcds_plugin

            reloaded = try_reload_srcds_plugin(target_session=self.cfg.srcds_session)
            if reloaded:
                self.oplog.record(trigger, f"索引重建成功并自动热重载插件 ({', '.join(reloaded)})")
            else:
                self.oplog.record(trigger, "索引重建成功（游戏内输入 !od_reload 即可同步最新菜单）")
        except Exception:  # pragma: no cover
            pass
        self._emit_stage("done", {"message": "收纳完成，列表已更新"})

    def list_campaigns_for_phrases(self) -> list[dict]:
        from . import coldlib

        data = coldlib.list_cold_campaigns(
            self.cfg.left4dead2_dir, self.cfg.library_root, getattr(self, "translations", None)
        )
        return data.get("campaigns") or []

    # ---- 实际文件操作 ------------------------------------------------
    def collect(self, trigger: str) -> IngestSummary:
        summary = IngestSummary()
        lib = self.cfg.library_root
        if not lib:
            self.hub.push_log("[收纳] 未配置冷库目录，操作取消")
            return summary

        manual_cache = Path(lib) / "_manual_cache"
        manual_cache.mkdir(parents=True, exist_ok=True)
        quarantine = Path(lib) / QUARANTINE_DIR

        archive_files = self.pending_archives()
        if archive_files:
            self.hub.push_log(f"[收纳] 发现 {len(archive_files)} 个压缩包，先解压提取 VPK")
            for arch in archive_files:
                if not self._wait_settled(arch):
                    summary.skipped.append(arch.name)
                    continue
                self._process_archive(arch, manual_cache, quarantine, summary)

        vpk_files = self.pending_vpks()
        for vpk in vpk_files:
            if not self._wait_settled(vpk):
                summary.skipped.append(vpk.name)
                continue
            self._ingest_one_vpk(vpk, manual_cache, quarantine, summary, trigger)

        if not summary.changed and not summary.quarantined:
            self.hub.push_log("[收纳] addons/ 根目录下没有可收纳的地图包，仅刷新索引")
        else:
            self.hub.push_log(
                f"[收纳] 完成：入库 {len(summary.moved)} 个 VPK"
                f"（合计 {summary.bytes_moved / 1048576.0:.1f} MB）"
                + (f"，隔离 {len(summary.quarantined)} 个残损文件" if summary.quarantined else "")
            )
        self._emit_stage("moved", {
            "message": (
                f"已入库 {len(summary.moved)} 个 VPK"
                + (f"，隔离 {len(summary.quarantined)} 个" if summary.quarantined else "")
                + "，准备重建索引"
            ),
            "moved": len(summary.moved),
            "quarantined": len(summary.quarantined),
            "extracted": len(summary.extracted),
            "archives": len(summary.archives),
        })
        return summary

    def _wait_settled(self, path: Path, timeout: float = 0.0) -> bool:
        """二次确认：文件此刻仍无人占用。"""
        holder = find_file_holder(path)
        if holder:
            self.hub.push_log(f"[收纳] {path.name} 仍被进程 {holder} 占用（可能还在上传），本轮跳过")
            return False
        return True

    def _ingest_one_vpk(
        self,
        src: Path,
        manual_cache: Path,
        quarantine: Path,
        summary: IngestSummary,
        trigger: str,
    ) -> None:
        check = vpkcheck.validate_vpk(src)
        if not check.ok:
            self._quarantine(src, quarantine, f"{check.reason}", summary, trigger)
            return

        fallback = {}
        try:
            info = self.sync.inspect_vpk(src, "manual_addons")
            clean_stem = self.sync.clean_display_title(src.stem)
            for mission in info.missions:
                if mission.name:
                    fallback[mission.name.lower()] = clean_stem or mission.display_title or mission.name
        except Exception:
            pass

        try:
            size = src.stat().st_size
            dst = manual_cache / src.name
            overwrote = dst.exists()
            if overwrote:
                dst.unlink()
            shutil.move(str(src), str(dst))
        except OSError as exc:
            self.oplog.record("收纳失败", f"移动 {src.name} 失败: {exc}")
            return

        summary.moved.append(src.name)
        summary.bytes_moved += size
        summary.fallback_names.update(fallback)
        tag = "覆盖更新" if overwrote else "新增入库"
        self.oplog.record(trigger, f"[{tag}] {src.name} ({size / 1048576.0:.1f} MB) -> _manual_cache/  [{check.describe()}]")

    def _process_archive(
        self,
        arch: Path,
        manual_cache: Path,
        quarantine: Path,
        summary: IngestSummary,
    ) -> None:
        lib = self.cfg.library_root
        assert lib is not None
        kind = archives.archive_kind(arch.name)
        need = archives.estimate_uncompressed_bytes(arch, kind)
        reserve = int(self.cfg.min_free_gb * (1024 ** 3))
        free = free_bytes(Path(lib))

        if need and free < need + reserve:
            msg = (
                f"[收纳] 跳过 {arch.name}：解压约需 {need / 1048576.0:.0f} MB，"
                f"冷库盘剩余 {free / 1048576.0:.0f} MB（需保留 {self.cfg.min_free_gb:.1f} GB）"
            )
            self.hub.push_log(msg)
            self.oplog.record("收纳拦截", msg)
            summary.skipped.append(arch.name)
            return

        work = Path(lib) / TMP_EXTRACT_DIR / f"{arch.stem}_{int(time.time())}"
        shutil.rmtree(work, ignore_errors=True)
        try:
            result = archives.extract_vpks(arch, work, hard_limit_bytes=max(1, free - reserve))
            if not result.ok:
                self.hub.push_log(f"[收纳] {arch.name} 解压失败：{result.error}")
                self.oplog.record("收纳失败", f"{arch.name} 解压失败：{result.error}")
                self._quarantine(arch, quarantine, f"压缩包损坏：{result.error}", summary, "解压")
                return

            if not result.vpks:
                keep = Path(lib) / ARCHIVE_KEEP_DIR
                keep.mkdir(parents=True, exist_ok=True)
                try:
                    shutil.move(str(arch), str(keep / arch.name))
                except OSError:
                    pass
                self.hub.push_log(f"[收纳] {arch.name} 里没有 VPK 文件，已移入冷库 {ARCHIVE_KEEP_DIR}/ 备查，不建库")
                self.oplog.record("收纳跳过", f"{arch.name} 内未发现 VPK，未建库")
                summary.archives.append(arch.name)
                return

            self.hub.push_log(f"[收纳] {arch.name} 解出 {len(result.vpks)} 个 VPK，开始逐个校验入库")
            for vpk in result.vpks:
                summary.extracted.append(vpk.name)
                self._ingest_one_vpk(vpk, manual_cache, quarantine, summary, f"解压({arch.name})")
            summary.archives.append(arch.name)
            try:
                arch.unlink(missing_ok=True)
            except OSError:
                pass
        finally:
            shutil.rmtree(work, ignore_errors=True)
            parent = Path(lib) / TMP_EXTRACT_DIR
            try:
                if parent.is_dir() and not any(parent.iterdir()):
                    parent.rmdir()
            except OSError:
                pass

    def _quarantine(
        self,
        src: Path,
        quarantine_dir: Path,
        reason: str,
        summary: IngestSummary,
        trigger: str,
    ) -> None:
        if not bool(self.cfg.cfg.get("ingest_quarantine_invalid", True)):
            summary.skipped.append(src.name)
            self.hub.push_log(f"[收纳] {src.name} 校验未通过，已跳过（未开启隔离）：{reason}")
            return
        quarantine_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        dest = quarantine_dir / f"{stamp}_{src.name}"
        try:
            shutil.move(str(src), str(dest))
        except OSError as exc:
            self.hub.push_log(f"[收纳] {src.name} 校验未通过且移动失败: {exc}")
            summary.skipped.append(src.name)
            return
        summary.quarantined.append(src.name)
        self.oplog.record("收纳拦截", f"{src.name} 未通过完整性校验，已移入 _quarantine/：{reason}")
        self.hub.push_log(f"[收纳] {src.name} 未通过完整性校验，已隔离：{reason}")
