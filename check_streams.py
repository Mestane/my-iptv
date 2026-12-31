import json
import os
import shutil
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from update import CHANNELS, OUTPUT_FILE

TIMEOUT = 15
MAX_ATTEMPTS = 3
RETRY_DELAY = 2
SLOW_THRESHOLD = 5.0
MAX_WORKERS = 4


def load_channels():
    channels = []
    seen_urls = set()
    name = None

    for line in OUTPUT_FILE.read_text(encoding="utf-8").splitlines():
        line = line.strip()

        if line.startswith("#EXTINF:"):
            name = line.rsplit(",", 1)[-1]

        elif line.startswith(("http://", "https://")) and name:
            if line not in seen_urls:
                channels.append((name, line))
                seen_urls.add(line)

            name = None

    return channels


def probe_stream(url):
    command = [
        "ffprobe",
        "-v",
        "error",
        "-show_entries",
        "stream=codec_type,codec_name,width,height",
        "-of",
        "json",
        url,
    ]

    started_at = time.monotonic()

    result = subprocess.run(
        command,
        capture_output=True,
        text=True,
        timeout=TIMEOUT,
        check=True,
    )

    elapsed = time.monotonic() - started_at
    data = json.loads(result.stdout)

    streams = data.get("streams", [])

    video = [stream for stream in streams if stream.get("codec_type") == "video"]

    audio = [stream for stream in streams if stream.get("codec_type") == "audio"]

    if not video:
        raise ValueError("No video stream detected")

    best_video = max(
        video,
        key=lambda stream: stream.get("width", 0) * stream.get("height", 0),
    )

    return {
        "latency": elapsed,
        "video_codec": best_video.get("codec_name", "unknown"),
        "audio_codec": (audio[0].get("codec_name", "unknown") if audio else "none"),
        "width": best_video.get("width", 0),
        "height": best_video.get("height", 0),
    }


def check_stream(channel):
    name, url = channel
    started_at = time.monotonic()
    last_error = ""

    for attempt in range(1, MAX_ATTEMPTS + 1):
        try:
            probe = probe_stream(url)

            status = (
                "SLOW" if probe["latency"] >= SLOW_THRESHOLD or attempt > 1 else "OK"
            )

            return {
                "name": name,
                "status": status,
                "attempts": attempt,
                "total": time.monotonic() - started_at,
                "error": "",
                **probe,
            }

        except subprocess.TimeoutExpired:
            last_error = f"Probe timed out after {TIMEOUT}s"

        except subprocess.CalledProcessError as error:
            last_error = (
                error.stderr.strip() or f"FFprobe exited with code {error.returncode}"
            )

        except (ValueError, OSError) as error:
            last_error = str(error)

        if attempt < MAX_ATTEMPTS:
            time.sleep(RETRY_DELAY)

    return {
        "name": name,
        "status": "FAILED",
        "latency": None,
        "attempts": MAX_ATTEMPTS,
        "total": time.monotonic() - started_at,
        "error": last_error,
    }


def generate_report(results):
    healthy = sum(r["status"] == "OK" for r in results)
    slow = sum(r["status"] == "SLOW" for r in results)
    failed = sum(r["status"] == "FAILED" for r in results)

    available = {result["name"] for result in results}
    missing = [name for name in CHANNELS if name not in available]

    status_labels = {
        "OK": "🟢 Healthy",
        "SLOW": "🟡 Slow",
        "FAILED": "🔴 Failed",
    }

    lines = [
        "## IPTV Stream Health Report",
        "",
        f"- **Healthy:** {healthy}",
        f"- **Slow:** {slow}",
        f"- **Failed:** {failed}",
        f"- **Total:** {len(results)}",
        f"- **Playlist coverage:** {len(available)}/{len(CHANNELS)}",
        f"- **Missing channels:** {', '.join(missing) or 'None'}",
        "",
        "| Channel | Status | Probe | Attempts | Total | Resolution | Video | Audio |",
        "|---|---|---:|---:|---:|---|---|---|",
    ]

    for result in results:
        latency = result["latency"]
        latency_text = f"{latency:.2f}s" if latency is not None else "-"

        resolution = (
            f"{result['width']}x{result['height']}"
            if result["status"] != "FAILED"
            else "-"
        )

        lines.append(
            f"| {result['name']} "
            f"| {status_labels[result['status']]} "
            f"| {latency_text} "
            f"| {result['attempts']} "
            f"| {result['total']:.2f}s "
            f"| {resolution} "
            f"| {result.get('video_codec', '-')} "
            f"| {result.get('audio_codec', '-')} |"
        )

    if failed:
        lines.extend(["", "### Failed Streams", ""])

        for result in results:
            if result["status"] == "FAILED":
                error = " ".join(result["error"].split())
                error = error.replace("&", "&amp;")
                error = error.replace("<", "&lt;")
                error = error.replace(">", "&gt;")
                lines.append(f"- **{result['name']}:** {error}")

    lines.extend(
        [
            "",
            "> Results reflect the network environment of the runner.",
            "> A failed probe does not necessarily mean the channel is unavailable everywhere.",
        ]
    )

    return "\n".join(lines) + "\n"


def write_summary(results):
    summary_path = os.environ.get("GITHUB_STEP_SUMMARY")

    if not summary_path:
        return

    with Path(summary_path).open("a", encoding="utf-8") as file:
        file.write(generate_report(results))


def main():
    if not shutil.which("ffprobe"):
        raise RuntimeError("FFprobe is not installed")

    channels = load_channels()

    if not channels:
        raise RuntimeError("No channels found in playlist")

    print(f"Checking {len(channels)} channels...\n")

    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as executor:
        results = list(executor.map(check_stream, channels))

    for result in results:
        name = result["name"]
        status = result["status"]
        latency = result["latency"]
        attempts = result["attempts"]
        total = result["total"]

        latency_text = f"{latency:.2f}s" if latency is not None else "-"

        media_info = ""

        if status != "FAILED":
            media_info = (
                f" | {result['width']}x{result['height']}"
                f" | {result['video_codec']}"
                f" | {result['audio_codec']}"
            )

        print(
            f"[{status:6}] {name:15} "
            f"probe={latency_text:>7} "
            f"attempts={attempts} "
            f"total={total:.2f}s"
            f"{media_info}"
        )

        if result["error"]:
            print(f"         Error: {result['error']}")

    print("\n--- Stream Health Report ---")
    print(f"Healthy: {sum(r['status'] == 'OK' for r in results)}")
    print(f"Slow:    {sum(r['status'] == 'SLOW' for r in results)}")
    print(f"Failed:  {sum(r['status'] == 'FAILED' for r in results)}")
    print(f"Total:   {len(results)}")

    write_summary(results)


if __name__ == "__main__":
    main()
