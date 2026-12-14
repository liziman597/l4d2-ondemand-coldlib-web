# -*- coding: utf-8 -*-
"""地图索引：冷库战役 + 官方 missions + 翻译名称 + 前缀兜底。"""

from __future__ import annotations

import unittest

import fake_env

env = fake_env.build_env()

import sync_workshop_maps as sync_mod  # noqa: E402

from l4d2_web import coldlib, mapindex  # noqa: E402

mapindex.bind_sync_module(sync_mod)
coldlib.bind_sync_module(sync_mod)

ONDEMAND_CFG = """\"OnDemandMaps\"
{
	\"deadcenter_x\"
	{
		\"display\"\t\t\"自定义战役A\"
		\"mission\"\t\t\"deadcenter_x\"
		\"gamemodes\"\t\t\"coop\"
		\"chapters\"
		{
			\"1\"
			{
				\"map\"\t\t\"dcx_m1\"
				\"display\"\t\"第一关\"
			}
			\"2\"
			{
				\"map\"\t\t\"dcx_m2\"
				\"display\"\t\"第二关\"
			}
			\"3\"
			{
				\"map\"\t\t\"dcx_m3\"
				\"display\"\t\"第三关\"
			}
		}
	}
}
"""

OFFICIAL_MAPS = [
    ("c1m1_hotel", "旅馆"),
    ("c1m2_streets", "街道"),
    ("c1m3_mall", "商场"),
    ("c1m4_atrium", "中庭"),
]


class MapIndexTest(unittest.TestCase):
    def setUp(self) -> None:
        fake_env.write_ondemand_cfg(env, ONDEMAND_CFG)
        fake_env.write_mission(env, "c1m1_hotel.txt", fake_env.mission_body("c1m1_hotel", "Dead Center", OFFICIAL_MAPS))
        fake_env.write_phrases(env, {"c1m1_hotel": "死亡中心"}, "chi")

    def test_custom_campaign_chapter(self) -> None:
        index = mapindex.MapIndex(env.srv)
        info = index.describe("dcx_m2")
        self.assertIsNotNone(info)
        self.assertEqual(info["campaign"], "自定义战役A")
        self.assertEqual(info["chapter"], 2)
        self.assertEqual(info["total"], 3)
        self.assertFalse(info["official"])

    def test_official_campaign_chapter(self) -> None:
        index = mapindex.MapIndex(env.srv)
        info = index.describe("c1m2_streets")
        self.assertIsNotNone(info)
        self.assertEqual(info["campaign"], "死亡中心")
        self.assertEqual(info["chapter"], 2)
        self.assertEqual(info["total"], 4)
        self.assertTrue(info["official"])

    def test_map_name_normalization(self) -> None:
        index = mapindex.MapIndex(env.srv)
        self.assertIsNotNone(index.describe("C1M2_STREETS.BSP"))
        self.assertIsNotNone(index.describe("maps/c1m2_streets"))

    def test_prefix_fallback_for_unknown_chapter(self) -> None:
        index = mapindex.MapIndex(env.srv)
        self.assertIsNotNone(index.describe("c1m1_hotel_vs"))

    def test_unknown_map(self) -> None:
        index = mapindex.MapIndex(env.srv)
        self.assertIsNone(index.describe("totally_unknown_map"))

    def test_missing_phrases_falls_back_to_display_title(self) -> None:
        (env.srv / "addons" / "sourcemod" / "translations" / "chi" / "missions.phrases.txt").unlink(missing_ok=True)
        (env.srv / "addons" / "sourcemod" / "translations" / "missions.phrases.txt").unlink(missing_ok=True)
        index = mapindex.MapIndex(env.srv)
        info = index.describe("c1m1_hotel")
        self.assertIsNotNone(info)
        self.assertEqual(info["campaign"], "Dead Center")

    def test_cached_index_rebuilds_after_change(self) -> None:
        index = mapindex.MapIndex(env.srv)
        first = index.describe("dcx_m1")
        self.assertIsNotNone(first)
        fake_env.write_ondemand_cfg(env, ONDEMAND_CFG.replace("dcx_m1", "dcx_new1"))
        # 清掉 2 秒节流，模拟"过了一会"
        index._last_build = 0.0
        index._signature = None
        self.assertIsNotNone(index.describe("dcx_new1"))


if __name__ == "__main__":
    unittest.main()
