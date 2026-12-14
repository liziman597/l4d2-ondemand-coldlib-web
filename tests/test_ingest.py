# -*- coding: utf-8 -*-
"""收纳流程：静默窗口、句柄检测、结构校验、隔离区、压缩包入库。"""

from __future__ import annotations

import time
import unittest
from pathlib import Path
from unittest import mock

import fake_env

env = fake_env.build_env()

import sync_workshop_maps as sync_mod  # noqa: E402

from l4d2_web import archives, phrases  # noqa: E402
from l4d2_web.config import RuntimeConfig, paths_for  # noqa: E402
from l4d2_web.events import EventHub  # noqa: E402
from l4d2_web.ingest import IngestService, is_file_open, is_temp_name  # noqa: E402
from l4d2_web.oplog import OpLog  # noqa: E402
from l4d2_web.tasks import TaskRunner  # noqa: E402

phrases.bind_sync_module(sync_mod)


class IngestTest(unittest.TestCase):
    def setUp(self) -> None:
        self.dir = fake_env.fresh_subdir("ingest")
        self.srv = env.srv
        self.lib = env.lib
        # 每个用例清空 addons/ 与冷库缓存
        for path in list((self.srv / "addons").glob("*")):
            if path.is_file():
                path.unlink()
        for sub in ("_manual_cache", "_quarantine", "_tmp_extract", "_archives"):
            target = self.lib / sub
            if target.is_dir():
                for item in target.iterdir():
                    if item.is_file():
                        item.unlink()
                    else:
                        import shutil

                        shutil.rmtree(item, ignore_errors=True)
        for camp in self.lib.iterdir():
            if camp.is_dir() and not camp.name.startswith("_"):
                import shutil

                shutil.rmtree(camp, ignore_errors=True)

        cfg = RuntimeConfig(paths_for(env.tools))
        cfg.cfg["ingest_settle_seconds"] = 60
        cfg.cfg["min_free_gb"] = 0.001
        cfg.save()
        self.hub = EventHub()
        self.oplog = OpLog(Path(self.dir / "ops.log"), self.hub)
        self.tasks = TaskRunner(paths_for(env.tools), self.hub, cfg.is_cold_mode)
        self.service = IngestService(cfg, self.hub, self.oplog, self.tasks, sync_mod)

    # ---- 基础判定 ----------------------------------------------------
    def test_temp_names_are_ignored(self) -> None:
        for name in (".hidden.vpk", "pak.part", "pak.tmp", "~pak.zip", "pak.crdownload"):
            self.assertTrue(is_temp_name(name), name)
        for name in ("pak.vpk", "maps.zip", "x.tgz"):
            self.assertFalse(is_temp_name(name), name)

    def test_open_handle_check_returns_false_on_windows(self) -> None:
        path = fake_env.write_vpk(self.srv / "addons" / "probe.vpk")
        self.assertFalse(is_file_open(path))

    def test_candidates_skip_partial_files(self) -> None:
        fake_env.write_vpk(self.srv / "addons" / "ok.vpk")
        (self.srv / "addons" / "upload.part").write_bytes(b"partial")
        names = [p.name for p in self.service._candidate_files()]
        self.assertEqual(names, ["ok.vpk"])

    # ---- 收纳 --------------------------------------------------------
    def test_valid_vpk_is_ingested(self) -> None:
        fake_env.write_vpk(self.srv / "addons" / "goodmap.vpk")
        summary = self.service.collect("test")
        self.assertEqual(summary.moved, ["goodmap.vpk"])
        self.assertTrue((self.lib / "_manual_cache" / "goodmap.vpk").is_file())
        self.assertFalse((self.srv / "addons" / "goodmap.vpk").exists())

    def test_truncated_vpk_is_quarantined(self) -> None:
        fake_env.write_vpk(self.srv / "addons" / "cutmap.vpk", truncate_bytes=40)
        summary = self.service.collect("test")
        self.assertEqual(summary.moved, [])
        self.assertEqual(summary.quarantined, ["cutmap.vpk"])
        self.assertFalse((self.srv / "addons" / "cutmap.vpk").exists())
        quarantined = list((self.lib / "_quarantine").glob("*cutmap.vpk"))
        self.assertEqual(len(quarantined), 1)
        self.assertFalse((self.lib / "_manual_cache" / "cutmap.vpk").exists())

    def test_zip_with_vpk_is_extracted_and_ingested(self) -> None:
        import zipfile

        archive = self.srv / "addons" / "bundle.zip"
        with zipfile.ZipFile(archive, "w") as zf:
            zf.writestr("maps/zipped.vpk", fake_env.write_vpk(self.dir / "zipped.vpk").read_bytes())
            zf.writestr("readme.txt", b"hi")
        summary = self.service.collect("test")
        self.assertIn("zipped.vpk", summary.moved)
        self.assertTrue((self.lib / "_manual_cache" / "zipped.vpk").is_file())
        self.assertFalse(archive.exists())

    def test_tgz_with_vpk_is_ingested(self) -> None:
        import io
        import tarfile

        outside = fake_env.write_vpk(self.dir / "tarmap.vpk")
        archive = self.srv / "addons" / "bundle.tgz"
        with tarfile.open(archive, "w:gz") as tf:
            info = tarfile.TarInfo("pack/tarmap.vpk")
            payload = outside.read_bytes()
            info.size = len(payload)
            tf.addfile(info, io.BytesIO(payload))
        summary = self.service.collect("test")
        self.assertIn("tarmap.vpk", summary.moved)
        self.assertFalse(archive.exists())

    def test_archive_without_vpk_is_kept_out_of_library(self) -> None:
        import zipfile

        archive = self.srv / "addons" / "docs.zip"
        with zipfile.ZipFile(archive, "w") as zf:
            zf.writestr("readme.txt", b"no maps")
        summary = self.service.collect("test")
        self.assertEqual(summary.moved, [])
        self.assertFalse((self.lib / "_manual_cache").joinpath("docs.zip").exists())
        self.assertTrue((self.lib / "_archives" / "docs.zip").is_file())

    def test_archive_in_tmp_extract_is_cleaned(self) -> None:
        import zipfile

        archive = self.srv / "addons" / "clean.zip"
        with zipfile.ZipFile(archive, "w") as zf:
            zf.writestr("a.vpk", fake_env.write_vpk(self.dir / "a.vpk").read_bytes())
        self.service.collect("test")
        tmp_root = self.lib / "_tmp_extract"
        self.assertFalse(tmp_root.is_dir() and any(tmp_root.iterdir()))

    # ---- 静默窗口 ----------------------------------------------------
    def test_watcher_does_not_ingest_before_settle(self) -> None:
        fake_env.write_vpk(self.srv / "addons" / "slow.vpk")
        with mock.patch.object(self.service, "start_ingest") as fake_start:
            self.service._watch_tick()
            self.assertEqual(fake_start.call_count, 0)
            self.service._watch_tick()
            self.assertEqual(fake_start.call_count, 0)

    def test_watcher_ingests_after_settle(self) -> None:
        path = fake_env.write_vpk(self.srv / "addons" / "done.vpk")
        self.service.cfg.cfg["ingest_settle_seconds"] = 60
        with mock.patch.object(self.service, "start_ingest") as fake_start:
            self.service._watch_tick()  # 第一次只记录大小
            self.service._last_sizes[path.name] = (path.stat().st_size, time.time() - 61)
            self.service._watch_tick()
            self.assertEqual(fake_start.call_count, 1)

    def test_watcher_skips_when_file_still_open(self) -> None:
        fake_env.write_vpk(self.srv / "addons" / "growing.vpk")
        self.service.cfg.cfg["ingest_settle_seconds"] = 60
        with mock.patch.object(self.service, "start_ingest") as fake_start, \
                mock.patch("l4d2_web.ingest.find_file_holder", return_value="sftp-server"):
            self.service._watch_tick()
            self.service._last_sizes["growing.vpk"] = (
                (self.srv / "addons" / "growing.vpk").stat().st_size,
                time.time() - 61,
            )
            self.service._watch_tick()
            self.assertEqual(fake_start.call_count, 0)

    def test_auto_ingest_disabled(self) -> None:
        fake_env.write_vpk(self.srv / "addons" / "ignored.vpk")
        self.service.cfg.cfg["auto_ingest_addons"] = False
        with mock.patch.object(self.service, "start_ingest") as fake_start:
            self.service._watch_tick()
            self.assertEqual(fake_start.call_count, 0)


if __name__ == "__main__":
    unittest.main()
