"""版本与更新记录：单一真源的一致性测试。

守住两件事：
1. 程序内展示 / CHANGELOG.md / 更新记录.txt 三处同源，不会各写一遍写歪；
2. 发版时「改了 VERSION 却忘了往 RELEASES 里加一条」会被测试直接拦下来。
"""
from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path

from app import changelog, paths


class TestChangelogData(unittest.TestCase):
    def test_current_matches_paths(self):
        cur = changelog.current()
        self.assertEqual(cur["version"], paths.VERSION)
        self.assertEqual(cur["channel"], paths.CHANNEL)
        self.assertEqual(cur["label"], paths.VERSION_LABEL)
        self.assertEqual(cur["name"], paths.APP_NAME)
        self.assertEqual(cur["en_name"], paths.APP_EN_NAME)

    def test_version_label_shape(self):
        self.assertTrue(paths.VERSION_LABEL.startswith(paths.CHANNEL + " "))
        self.assertRegex(paths.VERSION, r"^\d+\.\d+\.\d+$")
        self.assertEqual(paths.VERSION_LABEL, f"{paths.CHANNEL} {paths.VERSION}")

    def test_newest_release_is_current(self):
        """版本号改了就必须在 RELEASES 里加一条，否则「关于」页会显示不出当前版本。"""
        self.assertTrue(changelog.RELEASES, "RELEASES 不能为空")
        self.assertEqual(changelog.RELEASES[0]["version"], paths.VERSION)
        self.assertEqual(changelog.RELEASES[0]["channel"], paths.CHANNEL)

    def test_releases_are_well_formed(self):
        seen = set()
        for rel in changelog.RELEASES:
            self.assertNotIn(rel["version"], seen, f"版本 {rel['version']} 重复")
            seen.add(rel["version"])
            self.assertRegex(rel["date"], r"^\d{4}-\d{2}-\d{2}$")
            self.assertTrue(rel["title"])
            self.assertTrue(rel["groups"], f"{rel['version']} 没有任何条目")
            for group in rel["groups"]:
                self.assertTrue(group["name"])
                self.assertTrue(group["items"], f"{rel['version']} / {group['name']} 是空的")
                for item in group["items"]:
                    self.assertIsInstance(item, str)
                    self.assertTrue(item.strip())

    def test_versions_descend(self):
        def key(v: str):
            return tuple(int(x) for x in v.split("."))

        versions = [r["version"] for r in changelog.RELEASES]
        self.assertEqual(versions, sorted(versions, key=key, reverse=True))

    def test_public_payload_shape(self):
        pub = changelog.public()
        self.assertIn("current", pub)
        self.assertIn("releases", pub)
        self.assertEqual(pub["current"]["version"], paths.VERSION)
        self.assertGreaterEqual(len(pub["releases"]), 2)

    def test_markdown_contains_every_release(self):
        md = changelog.to_markdown()
        self.assertIn(paths.VERSION_LABEL, md)
        for rel in changelog.RELEASES:
            self.assertIn(f"## [{rel['channel']} {rel['version']}] - {rel['date']}", md)
        # 生成物不该出现未替换的占位符
        self.assertNotIn("{", md.replace("{ok}", ""))
        self.assertTrue(md.endswith("\n"))

    def test_plain_text_contains_every_release(self):
        txt = changelog.to_plain_text()
        self.assertIn(paths.VERSION_LABEL, txt)
        for rel in changelog.RELEASES:
            self.assertIn(f"{rel['channel']} {rel['version']}", txt)
        self.assertIn("\r\n", txt)  # 给记事本看的换行


class TestPathsOverrides(unittest.TestCase):
    def setUp(self):
        self._cache = paths._DATA_ROOT_CACHE
        self._new = os.environ.get(paths.ENV_DATA_DIR)
        self._old = os.environ.get(paths.ENV_DATA_DIR_LEGACY)
        os.environ.pop(paths.ENV_DATA_DIR, None)
        os.environ.pop(paths.ENV_DATA_DIR_LEGACY, None)
        paths._DATA_ROOT_CACHE = None

    def tearDown(self):
        for k, v in ((paths.ENV_DATA_DIR, self._new), (paths.ENV_DATA_DIR_LEGACY, self._old)):
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        paths._DATA_ROOT_CACHE = self._cache

    def test_new_env_var_wins(self):
        with tempfile.TemporaryDirectory() as a, tempfile.TemporaryDirectory() as b:
            os.environ[paths.ENV_DATA_DIR_LEGACY] = b
            os.environ[paths.ENV_DATA_DIR] = a
            self.assertEqual(paths.data_root(), Path(a))

    def test_legacy_env_var_still_supported(self):
        """老脚本 / 老文档里的 LEXIFORGE_DATA_DIR 仍要认得。"""
        with tempfile.TemporaryDirectory() as d:
            os.environ[paths.ENV_DATA_DIR_LEGACY] = d
            self.assertEqual(paths.data_root(), Path(d))


if __name__ == "__main__":
    unittest.main()
