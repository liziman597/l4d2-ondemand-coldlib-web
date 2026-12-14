# -*- coding: utf-8 -*-
"""A2S 协议解析与 ServerQuery 缓存（不依赖真实 srcds）。"""

from __future__ import annotations

import struct
import unittest
from unittest import mock

import fake_env

env = fake_env.build_env()

import sync_workshop_maps as sync_mod  # noqa: E402

from l4d2_web import mapindex, serverquery  # noqa: E402

mapindex.bind_sync_module(sync_mod)


def info_payload(players=3, max_players=8, bots=1, map_name="c1m2_streets", keywords="coop,versus"):
    body = b"\x49"  # 'I'
    body += b"\x11"  # protocol
    body += b"Test L4D2 Server\x00"
    body += map_name.encode() + b"\x00"
    body += b"left4dead2\x00"
    body += b"Left 4 Dead 2\x00"
    body += struct.pack("<H", 550)
    body += bytes([players, max_players, bots])
    body += b"d" + b"l"  # server type / environment
    body += b"\x00"  # visibility
    body += b"\x00"  # vac
    body += b"2.2.3.7\x00"
    body += b"\x20" + keywords.encode() + b"\x00"  # EDF: keywords
    return body


def players_payload(entries):
    body = b"\x44" + bytes([len(entries)])
    for index, (name, score, duration) in enumerate(entries):
        body += bytes([index]) + name.encode() + b"\x00" + struct.pack("<if", score, duration)
    return body


class A2SParseTest(unittest.TestCase):
    def test_parse_info(self) -> None:
        info, challenge = serverquery.parse_info(info_payload())
        self.assertIsNone(challenge)
        self.assertEqual(info.name, "Test L4D2 Server")
        self.assertEqual(info.map, "c1m2_streets")
        self.assertEqual((info.players, info.max_players, info.bots), (3, 8, 1))
        self.assertEqual(info.version, "2.2.3.7")
        self.assertEqual(info.keywords, "coop,versus")

    def test_parse_challenge(self) -> None:
        info, challenge = serverquery.parse_info(b"\x41\x01\x02\x03\x04")
        self.assertFalse(info.ok)
        self.assertEqual(challenge, b"\x01\x02\x03\x04")

    def test_parse_info_rejects_unknown_type(self) -> None:
        with self.assertRaises(serverquery.A2SError):
            serverquery.parse_info(b"\x99rest")

    def test_parse_players(self) -> None:
        entries = serverquery.parse_players(players_payload([("Alice", 120, 65.5), ("Bob", 30, 12.0)]))
        self.assertEqual([e.name for e in entries], ["Alice", "Bob"])
        self.assertEqual(entries[0].score, 120)
        self.assertAlmostEqual(entries[0].duration, 65.5, places=2)

    def test_parse_players_challenge(self) -> None:
        self.assertIsNone(serverquery.parse_players(b"\x41\xAA\xBB\xCC\xDD"))


class ServerQueryTest(unittest.TestCase):
    def setUp(self) -> None:
        fake_env.write_mission(
            env, "c1m1_hotel.txt",
            fake_env.mission_body("c1m1_hotel", "Dead Center", [
                ("c1m1_hotel", "旅馆"), ("c1m2_streets", "街道"),
                ("c1m3_mall", "商场"), ("c1m4_atrium", "中庭"),
            ]),
        )
        self.index = mapindex.MapIndex(env.srv)
        self.query = serverquery.ServerQuery(lambda: "127.0.0.1", lambda: 27013, self.index)

    def test_successful_query_maps_chapter(self) -> None:
        with mock.patch.object(serverquery, "query_info", return_value=serverquery.ServerInfo(
            name="S", map="c1m2_streets", players=2, max_players=8, bots=1, version="1"
        )), mock.patch.object(serverquery, "query_players", return_value=[
            serverquery.PlayerEntry("Alice", 10, 5.0)
        ]):
            data = self.query.get(with_players=True, force=True)
        self.assertTrue(data["ok"])
        self.assertEqual(data["players"], 2)
        self.assertEqual(data["max_players"], 8)
        self.assertEqual(data["chapter"], 2)
        self.assertEqual(data["chapter_total"], 4)
        self.assertEqual(data["campaign"], "Dead Center")
        self.assertEqual([p["name"] for p in data["players_list"]], ["Alice"])

    def test_player_query_failure_keeps_info(self) -> None:
        with mock.patch.object(serverquery, "query_info", return_value=serverquery.ServerInfo(
            name="S", map="c1m2_streets", players=1, max_players=8
        )), mock.patch.object(serverquery, "query_players", side_effect=OSError("timeout")):
            data = self.query.get(with_players=True, force=True)
        self.assertTrue(data["ok"])
        self.assertEqual(data["players_list"], [])
        self.assertIn("timeout", data["players_error"])

    def test_failure_returns_ok_false(self) -> None:
        with mock.patch.object(serverquery, "query_info", side_effect=OSError("unreachable")):
            data = self.query.get(with_players=True, force=True)
        self.assertFalse(data["ok"])
        self.assertIn("unreachable", data["error"])

    def test_cache_avoids_second_probe(self) -> None:
        with mock.patch.object(serverquery, "query_info", return_value=serverquery.ServerInfo(
            name="S", map="c1m1_hotel", players=0, max_players=8
        )) as patched, mock.patch.object(serverquery, "query_players", return_value=[]):
            self.query.get(with_players=True, force=True)
            self.query.get(with_players=True, force=False)
        self.assertEqual(patched.call_count, 1)

    def test_peek_does_not_probe(self) -> None:
        self.assertIsNone(self.query.peek())
        with mock.patch.object(serverquery, "query_info", return_value=serverquery.ServerInfo(
            name="S", map="c1m1_hotel", players=0, max_players=8
        )), mock.patch.object(serverquery, "query_players", return_value=[]):
            self.query.get(with_players=True, force=True)
        self.assertEqual(self.query.peek()["name"], "S")


if __name__ == "__main__":
    unittest.main()
