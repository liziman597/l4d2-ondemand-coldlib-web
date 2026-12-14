# -*- coding: utf-8 -*-
"""压缩包解压：zip / tgz / 损坏包 / 无 VPK / 路径穿越。"""

from __future__ import annotations

import io
import tarfile
import unittest
import zipfile

import fake_env

fake_env.build_env()

from l4d2_web import archives  # noqa: E402


def make_zip(path, members: dict[str, bytes]) -> None:
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zf:
        for name, data in members.items():
            zf.writestr(name, data)


def make_tgz(path, members: dict[str, bytes]) -> None:
    with tarfile.open(path, "w:gz") as tf:
        for name, data in members.items():
            info = tarfile.TarInfo(name)
            info.size = len(data)
            tf.addfile(info, io.BytesIO(data))


class ArchiveTest(unittest.TestCase):
    def setUp(self) -> None:
        self.dir = fake_env.fresh_subdir("archives")
        self.out = self.dir / "out"

    def test_kind_detection(self) -> None:
        self.assertEqual(archives.archive_kind("a.ZIP"), "zip")
        self.assertEqual(archives.archive_kind("a.tar.gz"), "tgz")
        self.assertEqual(archives.archive_kind("a.tgz"), "tgz")
        self.assertEqual(archives.archive_kind("a.vpk"), "")

    def test_zip_extracts_only_vpk(self) -> None:
        archive = self.dir / "pack.zip"
        make_zip(archive, {
            "docs/readme.txt": b"hello",
            "maps/c1m1_hotel.vpk": b"VPKDATA" * 10,
            "sub/c2m1_highway.vpk": b"SECOND",
        })
        result = archives.extract_vpks(archive, self.out)
        self.assertTrue(result.ok, result.error)
        names = sorted(p.name for p in result.vpks)
        self.assertEqual(names, ["c1m1_hotel.vpk", "c2m1_highway.vpk"])
        self.assertEqual((self.out / "c1m1_hotel.vpk").read_bytes(), b"VPKDATA" * 10)
        self.assertFalse((self.out / "readme.txt").exists())

    def test_truncated_zip_is_reported_as_damaged(self) -> None:
        archive = self.dir / "interrupted.zip"
        make_zip(archive, {"a.vpk": b"X" * 2048})
        raw = archive.read_bytes()
        archive.write_bytes(raw[: len(raw) - 60])  # 模拟上传中断，中央目录被截断
        result = archives.extract_vpks(archive, self.out)
        self.assertFalse(result.ok)
        self.assertIn("损坏", result.error)

    def test_corrupted_zip_payload_is_reported(self) -> None:
        archive = self.dir / "broken.zip"
        make_zip(archive, {"a.vpk": b"X" * 2048})
        raw = bytearray(archive.read_bytes())
        mid = len(raw) // 2
        raw[mid] ^= 0xFF
        archive.write_bytes(bytes(raw))
        result = archives.extract_vpks(archive, self.out)
        self.assertFalse(result.ok)
        self.assertTrue(result.error)

    def test_tgz_extracts_vpk(self) -> None:
        archive = self.dir / "pack.tgz"
        make_tgz(archive, {"a/bigmap.vpk": b"DATA" * 100, "notes.txt": b"x"})
        result = archives.extract_vpks(archive, self.out)
        self.assertTrue(result.ok, result.error)
        self.assertEqual([p.name for p in result.vpks], ["bigmap.vpk"])

    def test_archive_without_vpk(self) -> None:
        archive = self.dir / "nomap.zip"
        make_zip(archive, {"readme.txt": b"nothing here"})
        result = archives.extract_vpks(archive, self.out)
        self.assertTrue(result.ok)
        self.assertEqual(result.vpks, [])

    def test_zip_slip_is_flattened(self) -> None:
        archive = self.dir / "evil.zip"
        make_zip(archive, {"../../evil.vpk": b"PWNED"})
        result = archives.extract_vpks(archive, self.out)
        self.assertTrue(result.ok)
        self.assertEqual([p.name for p in result.vpks], ["evil.vpk"])
        self.assertTrue((self.out / "evil.vpk").is_file())
        self.assertFalse((self.dir / "evil.vpk").exists())

    def test_type_conflict_gets_unique_name(self) -> None:
        archive = self.dir / "dup.zip"
        make_zip(archive, {"a/m.vpk": b"AAA", "b/m.vpk": b"BBB"})
        result = archives.extract_vpks(archive, self.out)
        self.assertTrue(result.ok)
        names = sorted(p.name for p in result.vpks)
        self.assertEqual(len(names), 2)
        self.assertEqual(names[0], "m.vpk")
        self.assertEqual(names[1], "m_2.vpk")

    def test_estimate_size(self) -> None:
        archive = self.dir / "sized.zip"
        make_zip(archive, {"a.vpk": b"Z" * 1000})
        self.assertEqual(archives.estimate_uncompressed_bytes(archive, "zip"), 1000)


if __name__ == "__main__":
    unittest.main()
