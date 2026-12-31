import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from check_streams import generate_report, write_summary


class TestGenerateReport(unittest.TestCase):
    def setUp(self):
        self.results = [
            {
                "name": "TRT 1",
                "status": "OK",
                "latency": 1.25,
                "attempts": 1,
                "total": 1.25,
                "width": 1920,
                "height": 1080,
                "video_codec": "h264",
                "audio_codec": "aac",
                "error": "",
            },
            {
                "name": "ATV",
                "status": "SLOW",
                "latency": 6.50,
                "attempts": 1,
                "total": 6.50,
                "width": 1920,
                "height": 1080,
                "video_codec": "h264",
                "audio_codec": "aac",
                "error": "",
            },
            {
                "name": "DMAX",
                "status": "FAILED",
                "latency": None,
                "attempts": 3,
                "total": 5.20,
                "error": "403 Forbidden",
            },
        ]

    def test_report_heading(self):
        report = generate_report(self.results)

        self.assertIn("## IPTV Stream Health Report", report)

    def test_status_counts(self):
        report = generate_report(self.results)

        self.assertIn("- **Healthy:** 1", report)
        self.assertIn("- **Slow:** 1", report)
        self.assertIn("- **Failed:** 1", report)
        self.assertIn("- **Total:** 3", report)

    def test_playlist_coverage(self):
        with patch(
            "check_streams.CHANNELS",
            {"TRT 1": "", "ATV": "", "DMAX": "", "TLC": ""},
        ):
            report = generate_report(self.results)

        self.assertIn("- **Playlist coverage:** 3/4", report)
        self.assertIn("- **Missing channels:** TLC", report)

    def test_healthy_stream_row(self):
        report = generate_report(self.results)

        self.assertIn(
            "| TRT 1 | 🟢 Healthy | 1.25s | 1 | 1.25s | 1920x1080 | h264 | aac |",
            report,
        )

    def test_slow_stream_row(self):
        report = generate_report(self.results)

        self.assertIn(
            "| ATV | 🟡 Slow | 6.50s | 1 | 6.50s | 1920x1080 | h264 | aac |",
            report,
        )

    def test_failed_stream_row(self):
        report = generate_report(self.results)

        self.assertIn(
            "| DMAX | 🔴 Failed | - | 3 | 5.20s | - | - | - |",
            report,
        )

    def test_failed_stream_details(self):
        report = generate_report(self.results)

        self.assertIn("### Failed Streams", report)
        self.assertIn("- **DMAX:** 403 Forbidden", report)

    def test_no_failed_streams(self):
        report = generate_report(self.results[:2])

        self.assertNotIn("### Failed Streams", report)

    def test_error_html_escaping(self):
        self.results[2]["error"] = "<error> & forbidden"

        report = generate_report(self.results)

        self.assertIn("&lt;error&gt; &amp; forbidden", report)

    def test_empty_results(self):
        report = generate_report([])

        self.assertIn("- **Healthy:** 0", report)
        self.assertIn("- **Slow:** 0", report)
        self.assertIn("- **Failed:** 0", report)
        self.assertIn("- **Total:** 0", report)


class TestWriteSummary(unittest.TestCase):
    def test_missing_environment_variable(self):
        with patch.dict(os.environ, {}, clear=True):
            with patch("check_streams.generate_report") as generate:
                write_summary([])

                generate.assert_not_called()

    def test_writes_summary_file(self):
        with tempfile.TemporaryDirectory() as directory:
            summary = Path(directory) / "summary.md"

            with patch.dict(
                os.environ,
                {"GITHUB_STEP_SUMMARY": str(summary)},
            ):
                write_summary([])

            self.assertTrue(summary.exists())
            self.assertEqual(
                summary.read_text(encoding="utf-8"),
                generate_report([]),
            )

    def test_appends_existing_summary(self):
        with tempfile.TemporaryDirectory() as directory:
            summary = Path(directory) / "summary.md"
            summary.write_text("# Existing summary\n\n", encoding="utf-8")

            with patch.dict(
                os.environ,
                {"GITHUB_STEP_SUMMARY": str(summary)},
            ):
                write_summary([])

            self.assertEqual(
                summary.read_text(encoding="utf-8"),
                "# Existing summary\n\n" + generate_report([]),
            )


if __name__ == "__main__":
    unittest.main()
