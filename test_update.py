import re
import unittest

from update import (
    CHANNEL_GROUPS,
    CHANNELS,
    EPG_IDS,
    EPG_URL,
    OUTPUT_FILE,
    normalize,
)


class TestNormalize(unittest.TestCase):
    def test_resolution_removed(self):
        self.assertEqual(normalize("TRT 1 (1080p)"), "trt 1")

    def test_status_removed(self):
        self.assertEqual(normalize("TRT 1 [Geo-blocked]"), "trt 1")

    def test_case_insensitive(self):
        self.assertEqual(normalize("SHOW TV"), "show tv")

    def test_whitespace_removed(self):
        self.assertEqual(normalize("  TRT 1  "), "trt 1")


class TestPlaylist(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.content = OUTPUT_FILE.read_text(encoding="utf-8")
        cls.lines = cls.content.splitlines()
        cls.headers = [line for line in cls.lines if line.startswith("#EXTINF:")]

        cls.groups = {}

        for header in cls.headers:
            match = re.search(r'group-title="([^"]*)"', header)

            if match:
                group = match.group(1)
                name = header.rsplit(",", 1)[1]
                cls.groups.setdefault(group, []).append(name)

    def test_m3u_header(self):
        self.assertTrue(self.lines[0].startswith("#EXTM3U"))

    def test_epg_url(self):
        self.assertIn(f'x-tvg-url="{EPG_URL}"', self.lines[0])

    def test_channel_count(self):
        unique_names = {header.rsplit(",", 1)[1] for header in self.headers}

        max_entries = sum(len(names) for names in CHANNEL_GROUPS.values())

        self.assertGreaterEqual(len(unique_names), 18)
        self.assertLessEqual(len(unique_names), len(CHANNELS))
        self.assertLessEqual(len(self.headers), max_entries)

    def test_channel_group(self):
        for header in self.headers:
            with self.subTest(header=header):
                match = re.search(
                    r'group-title="([^"]*)"',
                    header,
                )

                self.assertIsNotNone(match)

                group = match.group(1)
                name = header.rsplit(",", 1)[1]

                self.assertIn(group, CHANNEL_GROUPS)
                self.assertIn(name, CHANNEL_GROUPS[group])

    def test_channel_order(self):
        for group, actual in self.groups.items():
            with self.subTest(group=group):
                expected = [name for name in CHANNEL_GROUPS[group] if name in actual]

                self.assertEqual(actual, expected)

    def test_no_duplicate_channels(self):
        for group, names in self.groups.items():
            with self.subTest(group=group):
                self.assertEqual(len(names), len(set(names)))

    def test_group_order(self):
        actual = list(self.groups)

        expected = [group for group in CHANNEL_GROUPS if group in self.groups]

        self.assertEqual(actual, expected)

    def test_group_channel_coverage(self):
        available = {header.rsplit(",", 1)[1] for header in self.headers}

        for group, configured in CHANNEL_GROUPS.items():
            with self.subTest(group=group):
                expected = [name for name in configured if name in available]

                self.assertEqual(
                    self.groups.get(group, []),
                    expected,
                )

    def test_group_configuration(self):
        for group, names in CHANNEL_GROUPS.items():
            with self.subTest(group=group):
                self.assertEqual(len(names), len(set(names)))

                for name in names:
                    self.assertIn(name, CHANNELS)

    def test_epg_mapping(self):
        for header in self.headers:
            name = header.rsplit(",", 1)[1]
            epg_id = EPG_IDS.get(name)

            if epg_id:
                with self.subTest(channel=name):
                    self.assertIn(f'tvg-id="{epg_id}"', header)

    def test_stream_urls(self):
        urls = [
            line for line in self.lines if line.strip() and not line.startswith("#")
        ]

        self.assertEqual(len(urls), len(self.headers))

        for url in urls:
            with self.subTest(url=url):
                self.assertRegex(url, r"^https?://")


if __name__ == "__main__":
    unittest.main()
