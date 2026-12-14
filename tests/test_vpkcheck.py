# -*- coding: utf-8 -*-
"""VPK 结构校验：合法、截断、缺分卷、v2、空树。"""

from __future__ import annotations

import unittest

import fake_env

fake_env.build_env()

from l4d2_web import vpkcheck  # noqa: E402


class VpkCheckTest(unittest.TestCase):
    def setUp(self) -> None:
        self.dir = fake_env.fresh_subdir("vpkcheck")

    def test_valid_v1(self) -> None:
        path = fake_env.write_vpk(self.dir / "good.vpk")
        result = vpkcheck.validate_vpk(path)
        self.assertTrue(result.ok, result.reason)
        self.assertGreaterEqual(result.entry_count, 1)

    def test_truncated_v1_is_rejected(self) -> None:
        path = fake_env.write_vpk(self.dir / "cut.vpk", truncate_bytes=40)
        result = vpkcheck.validate_vpk(path)
        self.assertFalse(result.ok)
        self.assertIn("截断", result.reason)

    def test_header_only_is_rejected(self) -> None:
        path = fake_env.write_vpk(self.dir / "tiny.vpk")
        with path.open("r+b") as fh:
            fh.truncate(10)
        result = vpkcheck.validate_vpk(path)
        self.assertFalse(result.ok)

    def test_not_a_vpk(self) -> None:
        path = self.dir / "random.vpk"
        path.write_bytes(b"NOTAVPK!" + b"\x00" * 100)
        result = vpkcheck.validate_vpk(path)
        self.assertFalse(result.ok)
        self.assertIn("签名", result.reason)
        self.assertFalse(vpkcheck.looks_like_vpk(path))

    def test_valid_v2(self) -> None:
        path = fake_env.write_vpk(self.dir / "v2.vpk", version=2)
        self.assertTrue(vpkcheck.validate_vpk(path).ok)

    def test_truncated_v2_is_rejected(self) -> None:
        path = fake_env.write_vpk(self.dir / "v2cut.vpk", version=2, truncate_bytes=8)
        result = vpkcheck.validate_vpk(path)
        self.assertFalse(result.ok)

    def test_multipart_ok(self) -> None:
        payload = b"VBSP" + b"x" * 4096
        fake_env.write_multipart_vpk(self.dir / "camp.vpk", self.dir / "camp_000.vpk", payload)
        result = vpkcheck.validate_vpk(self.dir / "camp.vpk")
        self.assertTrue(result.ok, result.reason)

    def test_multipart_missing_part(self) -> None:
        payload = b"VBSP" + b"x" * 4096
        fake_env.write_multipart_vpk(self.dir / "lost.vpk", self.dir / "lost_000.vpk", payload)
        (self.dir / "lost_000.vpk").unlink()
        result = vpkcheck.validate_vpk(self.dir / "lost.vpk")
        self.assertFalse(result.ok)
        self.assertTrue(result.missing_parts)

    def test_multipart_short_part(self) -> None:
        payload = b"VBSP" + b"x" * 4096
        fake_env.write_multipart_vpk(self.dir / "short.vpk", self.dir / "short_000.vpk", payload)
        with (self.dir / "short_000.vpk").open("r+b") as fh:
            fh.truncate(100)
        result = vpkcheck.validate_vpk(self.dir / "short.vpk")
        self.assertFalse(result.ok)
        self.assertTrue(result.short_parts)

    def test_empty_tree(self) -> None:
        path = fake_env.write_vpk(self.dir / "empty.vpk", files=[])
        result = vpkcheck.validate_vpk(path)
        self.assertFalse(result.ok)


if __name__ == "__main__":
    unittest.main()
