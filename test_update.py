import re
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from update import (
    CHANNEL_GROUPS,
    CHANNELS,
    EPG_IDS,
    EPG_URL,
    OUTPUT_FILE,
    SOURCE_URLS,
    fetch_channels,
    main,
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


class TestFetchChannels(unittest.TestCase):
    def fetch_playlist(self, content):
        with patch("update.urlopen") as mock_urlopen:
            response = mock_urlopen.return_value.__enter__.return_value
            response.read.return_value = content.encode("utf-8")

            return fetch_channels("https://example.com/playlist.m3u")

    def test_fetch_valid_channels(self):
        content = (
            "#EXTM3U\n"
            "#EXTINF:-1,TRT 1 (1080p)\n"
            "https://example.com/trt1.m3u8\n"
            "#EXTINF:-1,NBC WNBC\n"
            "https://example.com/nbc.m3u8\n"
        )

        channels = self.fetch_playlist(content)

        self.assertEqual(len(channels), 2)
        self.assertIn("trt 1", channels)
        self.assertIn("nbc wnbc", channels)

    def test_empty_playlist(self):
        self.assertEqual(
            self.fetch_playlist("#EXTM3U\n"),
            {},
        )

    def test_duplicate_channel_keeps_first(self):
        content = (
            "#EXTM3U\n"
            "#EXTINF:-1,TRT 1 (1080p)\n"
            "https://example.com/first.m3u8\n"
            "#EXTINF:-1,TRT 1 (720p)\n"
            "https://example.com/second.m3u8\n"
        )

        channels = self.fetch_playlist(content)

        self.assertEqual(len(channels), 1)
        self.assertEqual(
            channels["trt 1"][1],
            "https://example.com/first.m3u8",
        )

    def test_quoted_comma_in_header(self):
        content = (
            "#EXTM3U\n"
            '#EXTINF:-1 group-title="News,Entertainment",NBC WNBC\n'
            "https://example.com/nbc.m3u8\n"
        )

        channels = self.fetch_playlist(content)

        self.assertIn("nbc wnbc", channels)

    def test_download_failure(self):
        with patch("update.urlopen", side_effect=TimeoutError):
            with self.assertRaises(TimeoutError):
                fetch_channels("https://example.com/playlist.m3u")


class TestMain(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)

        self.output = Path(directory.name) / "channels.m3u"

        self.turkish = {
            "trt 1": [
                '#EXTINF:-1 group-title="General",TRT 1',
                "https://example.com/tr/trt1.m3u8",
            ],
            "nbc wnbc": [
                '#EXTINF:-1 group-title="General",NBC WNBC',
                "https://example.com/tr/wrong-nbc.m3u8",
            ],
        }

        self.foreign = {
            "nbc wnbc": [
                '#EXTINF:-1 group-title="Entertainment",NBC WNBC',
                "https://example.com/us/nbc.m3u8",
            ],
            "trt 1": [
                '#EXTINF:-1 group-title="General",TRT 1',
                "https://example.com/us/wrong-trt1.m3u8",
            ],
        }

    def generate_playlist(self):
        with (
            patch("update.OUTPUT_FILE", self.output),
            patch(
                "update.fetch_channels",
                side_effect=lambda url: {
                    SOURCE_URLS["tr"]: self.turkish,
                    SOURCE_URLS["us"]: self.foreign,
                }[url],
            ) as mock_fetch,
            patch("builtins.print"),
        ):
            main()

        return (
            self.output.read_text(encoding="utf-8"),
            mock_fetch,
        )

    def test_fetches_both_sources(self):
        _, mock_fetch = self.generate_playlist()

        self.assertEqual(mock_fetch.call_count, 2)
        mock_fetch.assert_any_call(SOURCE_URLS["tr"])
        mock_fetch.assert_any_call(SOURCE_URLS["us"])

    def test_turkish_channel_uses_correct_source(self):
        content, _ = self.generate_playlist()

        self.assertIn(
            "https://example.com/tr/trt1.m3u8",
            content,
        )
        self.assertNotIn(
            "https://example.com/us/wrong-trt1.m3u8",
            content,
        )

    def test_foreign_channel_uses_correct_source(self):
        content, _ = self.generate_playlist()

        self.assertIn(
            "https://example.com/us/nbc.m3u8",
            content,
        )
        self.assertNotIn(
            "https://example.com/tr/wrong-nbc.m3u8",
            content,
        )

    def test_foreign_channel_only_in_ilyas(self):
        content, _ = self.generate_playlist()

        headers = [
            line
            for line in content.splitlines()
            if line.startswith("#EXTINF:") and line.endswith(",NBC WNBC")
        ]

        self.assertEqual(len(headers), 1)
        self.assertIn('group-title="ilyas"', headers[0])

    def test_existing_playlist_preserved_on_download_failure(self):
        original = "#EXTM3U\n"
        self.output.write_text(original, encoding="utf-8")

        with (
            patch("update.OUTPUT_FILE", self.output),
            patch(
                "update.fetch_channels",
                side_effect=[self.turkish, TimeoutError()],
            ),
        ):
            with self.assertRaises(TimeoutError):
                main()

        self.assertEqual(
            self.output.read_text(encoding="utf-8"),
            original,
        )

    def test_no_matching_channels(self):
        with (
            patch("update.OUTPUT_FILE", self.output),
            patch("update.fetch_channels", return_value={}),
            patch("builtins.print"),
        ):
            with self.assertRaisesRegex(
                RuntimeError,
                "No matching channels found",
            ):
                main()

        self.assertFalse(self.output.exists())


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
