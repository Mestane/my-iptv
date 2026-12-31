import unittest

from update import CHANNELS, EPG_IDS, EPG_URL, OUTPUT_FILE, normalize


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

    def test_m3u_header(self):
        self.assertTrue(self.lines[0].startswith("#EXTM3U"))

    def test_epg_url(self):
        self.assertIn(f'x-tvg-url="{EPG_URL}"', self.lines[0])

    def test_channel_count(self):
        self.assertGreaterEqual(len(self.headers), 19)
        self.assertLessEqual(len(self.headers), len(CHANNELS))

    def test_channel_group(self):
        for header in self.headers:
            with self.subTest(header=header):
                self.assertIn(
                    'group-title="Ulusal Kanallar"',
                    header,
                )

    def test_channel_order(self):
        actual = [header.rsplit(",", 1)[1] for header in self.headers]

        expected = [name for name in CHANNELS if name in actual]

        self.assertEqual(actual, expected)

    def test_no_duplicate_channels(self):
        names = [header.rsplit(",", 1)[1] for header in self.headers]

        self.assertEqual(len(names), len(set(names)))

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
