import json
import subprocess
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from check_streams import (
    MAX_ATTEMPTS,
    SLOW_THRESHOLD,
    TIMEOUT,
    check_stream,
    load_channels,
    probe_stream,
)

TEST_URL = "https://example.com/live.m3u8"
TEST_CHANNEL = ("Test TV", TEST_URL)


def sample_probe(latency=1.0):
    return {
        "latency": latency,
        "video_codec": "h264",
        "audio_codec": "aac",
        "width": 1920,
        "height": 1080,
    }


class TestProbeStream(unittest.TestCase):
    @patch("check_streams.subprocess.run")
    def test_valid_stream(self, mock_run):
        mock_run.return_value = subprocess.CompletedProcess(
            args=[],
            returncode=0,
            stdout=json.dumps(
                {
                    "streams": [
                        {
                            "codec_type": "video",
                            "codec_name": "h264",
                            "width": 1920,
                            "height": 1080,
                        },
                        {
                            "codec_type": "audio",
                            "codec_name": "aac",
                        },
                    ]
                }
            ),
            stderr="",
        )

        result = probe_stream(TEST_URL)

        self.assertEqual(result["video_codec"], "h264")
        self.assertEqual(result["audio_codec"], "aac")
        self.assertEqual(result["width"], 1920)
        self.assertEqual(result["height"], 1080)

        mock_run.assert_called_once()

    @patch("check_streams.subprocess.run")
    def test_highest_resolution_selected(self, mock_run):
        mock_run.return_value = subprocess.CompletedProcess(
            args=[],
            returncode=0,
            stdout=json.dumps(
                {
                    "streams": [
                        {
                            "codec_type": "video",
                            "codec_name": "h264",
                            "width": 640,
                            "height": 360,
                        },
                        {
                            "codec_type": "video",
                            "codec_name": "h264",
                            "width": 2560,
                            "height": 1440,
                        },
                    ]
                }
            ),
            stderr="",
        )

        result = probe_stream(TEST_URL)

        self.assertEqual(result["width"], 2560)
        self.assertEqual(result["height"], 1440)

    @patch("check_streams.subprocess.run")
    def test_missing_video_stream(self, mock_run):
        mock_run.return_value = subprocess.CompletedProcess(
            args=[],
            returncode=0,
            stdout=json.dumps(
                {
                    "streams": [
                        {
                            "codec_type": "audio",
                            "codec_name": "aac",
                        }
                    ]
                }
            ),
            stderr="",
        )

        with self.assertRaisesRegex(ValueError, "No video stream detected"):
            probe_stream(TEST_URL)

    @patch("check_streams.subprocess.run")
    def test_invalid_json(self, mock_run):
        mock_run.return_value = subprocess.CompletedProcess(
            args=[],
            returncode=0,
            stdout="invalid json",
            stderr="",
        )

        with self.assertRaises(json.JSONDecodeError):
            probe_stream(TEST_URL)


class TestCheckStream(unittest.TestCase):
    @patch("check_streams.probe_stream")
    def test_healthy_stream(self, mock_probe):
        mock_probe.return_value = sample_probe()

        result = check_stream(TEST_CHANNEL)

        self.assertEqual(result["status"], "OK")
        self.assertEqual(result["attempts"], 1)
        self.assertEqual(result["error"], "")

        mock_probe.assert_called_once_with(TEST_URL)

    @patch("check_streams.probe_stream")
    def test_slow_stream(self, mock_probe):
        mock_probe.return_value = sample_probe(latency=SLOW_THRESHOLD + 1)

        result = check_stream(TEST_CHANNEL)

        self.assertEqual(result["status"], "SLOW")
        self.assertEqual(result["attempts"], 1)

    @patch("check_streams.probe_stream")
    def test_slow_threshold_boundary(self, mock_probe):
        mock_probe.return_value = sample_probe(latency=SLOW_THRESHOLD)

        result = check_stream(TEST_CHANNEL)

        self.assertEqual(result["status"], "SLOW")

    @patch("check_streams.time.sleep")
    @patch("check_streams.probe_stream")
    def test_retry_success(self, mock_probe, mock_sleep):
        mock_probe.side_effect = [
            subprocess.TimeoutExpired("ffprobe", TIMEOUT),
            sample_probe(),
        ]

        result = check_stream(TEST_CHANNEL)

        self.assertEqual(result["status"], "SLOW")
        self.assertEqual(result["attempts"], 2)
        self.assertEqual(mock_probe.call_count, 2)
        mock_sleep.assert_called_once()

    @patch("check_streams.time.sleep")
    @patch("check_streams.probe_stream")
    def test_all_attempts_timeout(self, mock_probe, mock_sleep):
        mock_probe.side_effect = subprocess.TimeoutExpired("ffprobe", TIMEOUT)

        result = check_stream(TEST_CHANNEL)

        self.assertEqual(result["status"], "FAILED")
        self.assertEqual(result["attempts"], MAX_ATTEMPTS)
        self.assertIsNone(result["latency"])
        self.assertIn("timed out", result["error"])
        self.assertEqual(mock_probe.call_count, MAX_ATTEMPTS)
        self.assertEqual(mock_sleep.call_count, MAX_ATTEMPTS - 1)

    @patch("check_streams.time.sleep")
    @patch("check_streams.probe_stream")
    def test_forbidden_stream(self, mock_probe, mock_sleep):
        mock_probe.side_effect = subprocess.CalledProcessError(
            returncode=1,
            cmd="ffprobe",
            stderr="403 Forbidden",
        )

        result = check_stream(TEST_CHANNEL)

        self.assertEqual(result["status"], "FAILED")
        self.assertEqual(result["attempts"], MAX_ATTEMPTS)
        self.assertIn("403 Forbidden", result["error"])


class TestLoadChannels(unittest.TestCase):
    def load_playlist(self, content):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "channels.m3u"
            path.write_text(content, encoding="utf-8")

            with patch("check_streams.OUTPUT_FILE", path):
                return load_channels()

    def test_unique_streams(self):
        content = (
            "#EXTM3U\n"
            "#EXTINF:-1,TRT 1\n"
            "https://example.com/trt1.m3u8\n"
            "#EXTINF:-1,Kanal D\n"
            "https://example.com/kanald.m3u8\n"
        )

        channels = self.load_playlist(content)

        self.assertEqual(
            channels,
            [
                ("TRT 1", "https://example.com/trt1.m3u8"),
                ("Kanal D", "https://example.com/kanald.m3u8"),
            ],
        )

    def test_duplicate_streams_across_groups(self):
        content = (
            "#EXTM3U\n"
            '#EXTINF:-1 group-title="Ulusal Kanallar",TRT 1\n'
            "https://example.com/trt1.m3u8\n"
            '#EXTINF:-1 group-title="ilyas",TRT 1\n'
            "https://example.com/trt1.m3u8\n"
        )

        channels = self.load_playlist(content)

        self.assertEqual(
            channels,
            [("TRT 1", "https://example.com/trt1.m3u8")],
        )

    def test_empty_playlist(self):
        self.assertEqual(
            self.load_playlist("#EXTM3U\n"),
            [],
        )

    def test_preserves_channel_order(self):
        content = (
            "#EXTM3U\n"
            "#EXTINF:-1,CNBC-e\n"
            "https://example.com/cnbc.m3u8\n"
            "#EXTINF:-1,TRT 1\n"
            "https://example.com/trt1.m3u8\n"
        )

        channels = self.load_playlist(content)

        self.assertEqual(
            [name for name, _ in channels],
            ["CNBC-e", "TRT 1"],
        )


if __name__ == "__main__":
    unittest.main()
