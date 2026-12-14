# -*- coding: utf-8 -*-
"""v2.2 / v2.3 新增能力的单元测试：VPK 重命名校验、在线改名、操作 IP 追溯、远程换图护栏。"""

from __future__ import annotations

import unittest
from pathlib import Path

import fake_env

env = fake_env.build_env()

import sync_workshop_maps as sync_mod  # noqa: E402

from l4d2_web import coldlib, phrases, translations  # noqa: E402
from l4d2_web.oplog import OpLog, get_operator_ip, reset_operator_ip, set_operator_ip  # noqa: E402

translations.bind_sync_module(sync_mod)
coldlib.bind_sync_module(sync_mod)
phrases.bind_sync_module(sync_mod)

ONDEMAND_CFG = """\"OnDemandMaps\"
{
	\"camp_a\"
	{
		\"display\"\t\t\"Original Name\"
		\"mission\"\t\t\"camp_a\"
		\"gamemodes\"\t\t\"coop\"
		\"chapters\"
		{
			\"1\"
			{
				\"map\"\t\t\"ca_m1\"
				\"display\"\t\"1: One\"
			}
			\"2\"
			{
				\"map\"\t\t\"ca_m2\"
				\"display\"\t\"2: Two\"
			}
		}
	}
}
"""


class VpkStemValidationTest(unittest.TestCase):
    def test_accepts_plain_names(self) -> None:
        for name in ("good_map", "地图_01", "map-v2", "Map Name"):
            ok, cleaned, err = coldlib.validate_vpk_stem(name)
            self.assertTrue(ok, f"{name} -> {err}")
            self.assertEqual(cleaned, name.strip())

    def test_strips_vpk_suffix(self) -> None:
        ok, cleaned, _ = coldlib.validate_vpk_stem("mymap.vpk")
        self.assertTrue(ok)
        self.assertEqual(cleaned, "mymap")

    def test_rejects_dot_before_extension(self) -> None:
        ok, _, err = coldlib.validate_vpk_stem("v1.3")
        self.assertFalse(ok)
        self.assertIn("点号", err)

    def test_rejects_other_extensions(self) -> None:
        for name in ("evil.exe", "pack.zip", "map.bsp"):
            ok, _, _ = coldlib.validate_vpk_stem(name)
            self.assertFalse(ok, name)

    def test_rejects_path_and_shell_chars(self) -> None:
        for name in ("a/b", "a\\b", "a;b", "a&b", "$(x)", "a|b", "a*b"):
            ok, _, _ = coldlib.validate_vpk_stem(name)
            self.assertFalse(ok, name)

    def test_rejects_leading_dash_and_too_long(self) -> None:
        self.assertFalse(coldlib.validate_vpk_stem("-abc")[0])
        self.assertFalse(coldlib.validate_vpk_stem("x" * 81)[0])

    def test_rejects_empty(self) -> None:
        self.assertFalse(coldlib.validate_vpk_stem("   ")[0])


class OperatorIpTest(unittest.TestCase):
    def setUp(self) -> None:
        self.path = fake_env.fresh_subdir("opip") / "ops.log"
        self.log = OpLog(self.path, hub=_NoopHub())

    def test_ip_is_recorded(self) -> None:
        token = set_operator_ip("203.0.113.7")
        try:
            self.log.record("测试", "带 IP 的操作")
        finally:
            reset_operator_ip(token)
        line = self.path.read_text(encoding="utf-8").strip()
        self.assertIn("[203.0.113.7]", line)
        self.assertIn("带 IP 的操作", line)

    def test_default_is_system(self) -> None:
        self.assertEqual(get_operator_ip(), "system")
        self.log.record("后台巡检", "自动任务")
        self.assertIn("[system]", self.path.read_text(encoding="utf-8"))

    def test_explicit_ip_argument_overrides(self) -> None:
        self.log.record("测试", "显式 IP", ip="198.51.100.9")
        self.assertIn("[198.51.100.9]", self.path.read_text(encoding="utf-8"))


class _NoopHub:
    def push_log(self, *_a, **_kw) -> None:
        pass

    def push_event(self, *_a, **_kw) -> None:
        pass


class OnlineRenameTest(unittest.TestCase):
    def setUp(self) -> None:
        fake_env.write_ondemand_cfg(env, ONDEMAND_CFG)
        base = env.srv / "addons" / "sourcemod" / "translations"
        for child in list(base.rglob("*.txt")):
            child.unlink()
        self.base = base
        self.cfg_path = env.srv / "addons" / "sourcemod" / "configs" / "ondemand_maps.cfg"
        self.log = OpLog(fake_env.fresh_subdir("rename") / "ops.log", _NoopHub())
        self.ti = translations.TranslationIndex(env.srv)

    def test_rename_writes_chi_file_and_patches_cfg(self) -> None:
        result = phrases.set_campaign_display_name(env.srv, "camp_a", "新中文名", self.log, self.ti)
        self.assertTrue(result["ok"], result)
        chi = self.base / "chi" / "missions.phrases.txt"
        self.assertTrue(chi.is_file())
        self.assertIn("新中文名", chi.read_text(encoding="utf-8-sig"))
        self.assertIn("新中文名", self.cfg_path.read_text(encoding="utf-8"))
        self.assertEqual(self.ti.campaign_name("camp_a"), "新中文名")

    def test_rename_rejects_empty(self) -> None:
        result = phrases.set_campaign_display_name(env.srv, "camp_a", "   ", self.log, self.ti)
        self.assertFalse(result["ok"])

    def test_rename_does_not_touch_existing_english(self) -> None:
        en = self.base / "missions.phrases.txt"
        en.write_text(
            '"Phrases"\n{\n\t"camp_a"\n\t{\n\t\t"en"\t\t"Keep Me"\n\t}\n}\n', encoding="utf-8"
        )
        phrases.set_campaign_display_name(env.srv, "camp_a", "中文名", self.log, self.ti)
        self.assertIn("Keep Me", en.read_text(encoding="utf-8-sig"))


class SwitchMapGuardTest(unittest.TestCase):
    def setUp(self) -> None:
        fake_env.write_ondemand_cfg(env, ONDEMAND_CFG)
        self.log = OpLog(fake_env.fresh_subdir("switch") / "ops.log", _NoopHub())
        # 冷模式开启（fake_env 默认会写 .cold_mode_enabled）
        (env.lib / ".cold_mode_enabled").write_text("1", encoding="utf-8")
        (env.lib / "camp_a").mkdir(parents=True, exist_ok=True)
        fake_env.write_vpk(env.lib / "camp_a" / "camp_a.vpk")

    def test_missing_campaign(self) -> None:
        result = coldlib.switch_cold_campaign_map(env.srv, env.lib, "nope", "", "l4d2", self.log)
        self.assertFalse(result["ok"])
        self.assertIn("不存在", result["error"])

    def test_chapter_not_in_campaign(self) -> None:
        result = coldlib.switch_cold_campaign_map(env.srv, env.lib, "camp_a", "zz_m9", "l4d2", self.log)
        self.assertFalse(result["ok"])
        self.assertIn("不属于", result["error"])

    def test_illegal_map_code(self) -> None:
        result = coldlib.switch_cold_campaign_map(env.srv, env.lib, "camp_a", "../evil", "l4d2", self.log)
        self.assertFalse(result["ok"])
        self.assertIn("非法", result["error"])

    def test_helper_offline_blocks_mount(self) -> None:
        hb = env.srv / "addons" / "sourcemod" / "data" / "ondemand_maps" / "heartbeat.txt"
        hb.unlink(missing_ok=True)
        result = coldlib.switch_cold_campaign_map(env.srv, env.lib, "camp_a", "ca_m1", "l4d2", self.log)
        self.assertFalse(result["ok"])
        self.assertIn("守护进程", result["error"])


if __name__ == "__main__":
    unittest.main()
