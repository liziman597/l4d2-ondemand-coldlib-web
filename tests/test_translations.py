# -*- coding: utf-8 -*-
"""翻译文件索引：改名字后网页立即生效（不需要重建索引）。"""

from __future__ import annotations

import os
import unittest

import fake_env

env = fake_env.build_env()

import sync_workshop_maps as sync_mod  # noqa: E402

from l4d2_web import coldlib, mapindex, phrases, translations  # noqa: E402

translations.bind_sync_module(sync_mod)
coldlib.bind_sync_module(sync_mod)
mapindex.bind_sync_module(sync_mod)
phrases.bind_sync_module(sync_mod)

ONDEMAND_CFG = """\"OnDemandMaps\"
{
	\"camp_a\"
	{
		\"display\"\t\t\"Original English A\"
		\"mission\"\t\t\"camp_a\"
		\"gamemodes\"\t\t\"coop\"
		\"chapters\"
		{
			\"1\"
			{
				\"map\"\t\t\"ca_m1\"
				\"display\"\t\"1: Chapter One\"
			}
			\"2\"
			{
				\"map\"\t\t\"ca_m2\"
				\"display\"\t\"2: Chapter Two\"
			}
		}
	}
}
"""


class TranslationIndexTest(unittest.TestCase):
    def setUp(self) -> None:
        self.dir = fake_env.fresh_subdir("translations")
        base = env.srv / "addons" / "sourcemod" / "translations"
        for child in list(base.rglob("*.txt")):
            child.unlink()
        self.base = base

    def _write(self, name: str, entries: dict[str, str], lang: str = "chi") -> None:
        lines = ['"Phrases"', "{"]
        for key, value in entries.items():
            lines += [f'\t"{key}"', "\t{", f'\t\t"{lang}"\t\t"{value}"', "\t}"]
        lines.append("}")
        path = self.base / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("\n".join(lines) + "\n", encoding="utf-8-sig")

    def test_campaign_name_from_missions_name(self) -> None:
        self._write("missions_name.phrases.txt", {"camp_a": "战役A中文名"})
        index = translations.TranslationIndex(env.srv)
        self.assertEqual(index.campaign_name("camp_a", "Original English A"), "战役A中文名")

    def test_missions_phrases_is_fallback(self) -> None:
        # 老版本让用户改的就是这个文件，继续认它
        self._write("missions.phrases.txt", {"camp_a": "旧文件里的名字"})
        index = translations.TranslationIndex(env.srv)
        self.assertEqual(index.campaign_name("camp_a", ""), "旧文件里的名字")

    def test_missions_phrases_takes_priority_over_legacy_name_file(self) -> None:
        # v2.1.1 起：missions.phrases.txt 是主文件，missions_name.phrases.txt 仅作旧命名兼容
        self._write("missions_name.phrases.txt", {"camp_a": "旧命名的名字"})
        self._write("missions.phrases.txt", {"camp_a": "主文件的名字"})
        index = translations.TranslationIndex(env.srv)
        self.assertEqual(index.campaign_name("camp_a", ""), "主文件的名字")

    def test_chapter_name_from_maps_map(self) -> None:
        self._write("maps_map.phrases.txt", {"ca_m2": "第二关中文"})
        index = translations.TranslationIndex(env.srv)
        self.assertEqual(index.chapter_name("ca_m2", "2: Chapter Two"), "第二关中文")

    def test_missing_everything_returns_empty(self) -> None:
        index = translations.TranslationIndex(env.srv)
        self.assertEqual(index.campaign_name("nope", "nope"), "")
        self.assertEqual(index.chapter_name("nope", ""), "")

    def test_cache_picks_up_file_change(self) -> None:
        self._write("missions_name.phrases.txt", {"camp_a": "v1"})
        index = translations.TranslationIndex(env.srv)
        self.assertEqual(index.campaign_name("camp_a"), "v1")
        self._write("missions_name.phrases.txt", {"camp_a": "v2"})
        # 模拟 mtime 变化（有些文件系统时间精度较粗）
        path = self.base / "missions_name.phrases.txt"
        st = path.stat()
        os.utime(path, (st.st_atime, st.st_mtime + 5))
        self.assertEqual(index.campaign_name("camp_a"), "v2")

    def test_stats_lists_files(self) -> None:
        self._write("missions_name.phrases.txt", {"a": "A"})
        index = translations.TranslationIndex(env.srv)
        stats = index.stats()
        self.assertTrue(any(f["name"] == "missions_name.phrases.txt" and f["exists"] for f in stats["files"]))
        self.assertGreaterEqual(stats["counts"]["missions_name"], 1)


class ColdLibraryTranslationOverlayTest(unittest.TestCase):
    def setUp(self) -> None:
        fake_env.write_ondemand_cfg(env, ONDEMAND_CFG)
        base = env.srv / "addons" / "sourcemod" / "translations"
        for child in list(base.rglob("*.txt")):
            child.unlink()
        self.base = base
        for camp in env.lib.iterdir():
            if camp.is_dir() and not camp.name.startswith("_"):
                import shutil

                shutil.rmtree(camp, ignore_errors=True)
        camp_dir = env.lib / "camp_a"
        camp_dir.mkdir()
        fake_env.write_vpk(camp_dir / "camp_a.vpk")

    def _write(self, name: str, entries: dict[str, str]) -> None:
        lines = ['"Phrases"', "{"]
        for key, value in entries.items():
            lines += [f'\t"{key}"', "\t{", f'\t\t"chi"\t\t"{value}"', "\t}"]
        lines.append("}")
        (self.base / name).write_text("\n".join(lines) + "\n", encoding="utf-8-sig")

    def test_display_overridden_by_translation(self) -> None:
        self._write("missions_name.phrases.txt", {"camp_a": "战役A"})
        self._write("maps_map.phrases.txt", {"ca_m2": "第二关"})
        index = translations.TranslationIndex(env.srv)
        data = coldlib.list_cold_campaigns(env.srv, env.lib, index)
        camp = next(c for c in data["campaigns"] if c["key"] == "camp_a")
        self.assertEqual(camp["display"], "战役A")
        self.assertEqual(camp["chapters"][1]["display"], "第二关")

    def test_without_translations_uses_cfg(self) -> None:
        data = coldlib.list_cold_campaigns(env.srv, env.lib, None)
        camp = next(c for c in data["campaigns"] if c["key"] == "camp_a")
        self.assertEqual(camp["display"], "Original English A")

    def test_new_translation_applies_after_invalidate(self) -> None:
        index = translations.TranslationIndex(env.srv)
        data = coldlib.list_cold_campaigns(env.srv, env.lib, index)
        self.assertEqual(next(c for c in data["campaigns"] if c["key"] == "camp_a")["display"], "Original English A")
        self._write("missions_name.phrases.txt", {"camp_a": "改过的名字"})
        path = self.base / "missions_name.phrases.txt"
        st = path.stat()
        os.utime(path, (st.st_atime, st.st_mtime + 5))
        index.invalidate()
        data = coldlib.list_cold_campaigns(env.srv, env.lib, index)
        self.assertEqual(next(c for c in data["campaigns"] if c["key"] == "camp_a")["display"], "改过的名字")

    def test_mapindex_uses_translation_for_campaign(self) -> None:
        self._write("missions_name.phrases.txt", {"camp_a": "战役A"})
        index = translations.TranslationIndex(env.srv)
        mi = mapindex.MapIndex(env.srv, translations=index)
        info = mi.describe("ca_m1")
        self.assertIsNotNone(info)
        self.assertEqual(info["campaign"], "战役A")


class PhrasesTargetTest(unittest.TestCase):
    def setUp(self) -> None:
        base = env.srv / "addons" / "sourcemod" / "translations"
        for child in list(base.rglob("*.txt")):
            child.unlink()
        self.base = base

    def test_autofill_writes_missions_and_chi_variants(self) -> None:
        index = translations.TranslationIndex(env.srv)
        phrases.sync_missing_mission_phrases(
            env.srv, [{"mission": "newcamp", "display": "新战役"}], None, None, index
        )
        self.assertTrue((self.base / "missions.phrases.txt").is_file())
        self.assertTrue((self.base / "chi" / "missions.phrases.txt").is_file())
        self.assertFalse((self.base / "missions_name.phrases.txt").exists())
        text = (self.base / "chi" / "missions.phrases.txt").read_text(encoding="utf-8-sig")
        self.assertIn("newcamp", text)

    def test_existing_entry_not_overwritten(self) -> None:
        path = self.base / "chi" / "missions.phrases.txt"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            '"Phrases"\n{\n\t"newcamp"\n\t{\n\t\t"chi"\t\t"我手写的名字"\n\t}\n}\n', encoding="utf-8"
        )
        index = translations.TranslationIndex(env.srv)
        phrases.sync_missing_mission_phrases(
            env.srv, [{"mission": "newcamp", "display": "自动名字"}], None, None, index
        )
        text = path.read_text(encoding="utf-8-sig")
        self.assertIn("我手写的名字", text)
        self.assertNotIn("自动名字", text)


if __name__ == "__main__":
    unittest.main()
