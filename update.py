import re
from pathlib import Path
from urllib.request import urlopen

SOURCE_URL = "https://iptv-org.github.io/iptv/countries/tr.m3u"
OUTPUT_FILE = Path(__file__).parent / "channels.m3u"
EPG_URL = "https://epgshare01.online/epgshare01/epg_ripper_TR1.xml.gz"

CHANNELS = {
    "TRT 1": "TRT 1",
    "ATV": "ATV (Turkiye)",
    "Kanal D": "Kanal D (Turkiye)",
    "Show TV": "Show TV",
    "Star TV": "Star TV (Turkiye)",
    "NOW": "NOW",
    "TV8": "TV8 (Turkiye)",
    "TV8.5": "TV8.5",
    "Beyaz TV": "Beyaz TV",
    "CNN Türk": "CNN Turk",
    "TRT Haber": "TRT Haber",
    "Habertürk": "Haberturk TV",
    "NTV": "NTV (Turkiye)",
    "Halk TV": "Halk TV SD",
    "A Haber": "A Haber",
    "TRT Spor": "TRT Spor",
    "TRT Belgesel": "TRT Belgesel",
    "DMAX": "DMAX (Turkiye)",
    "TLC": "TLC",
    "360": "360",
    "A Spor": "A Spor SD",
}

EPG_IDS = {
    "TRT 1": "TRT.1.HD.tr",
    "ATV": "ATV.HD.tr",
    "Kanal D": "KANAL.D.HD.tr",
    "Show TV": "SHOW.TV.HD.tr",
    "Star TV": "STAR.TV.HD.tr",
    "NOW": "FOX.HD.tr",
    "TV8": "TV8.HD.tr",
    "Beyaz TV": "BEYAZ.TV.HD.tr",
    "CNN Türk": "CNN.TÜRK.HD.tr",
    "TRT Haber": "TRT.HABER.HD.tr",
    "Habertürk": "HABERTÜRK.HD.tr",
    "NTV": "NTV.HD.tr",
    "A Haber": "A.HABER.HD.tr",
    "TRT Spor": "TRT.SPOR.HD.tr",
    "TRT Belgesel": "TRT.BELGESEL.HD.tr",
    "DMAX": "DMAX.HD.tr",
    "360": "360.HD.tr",
    "A Spor": "A.SPOR.HD.tr",
    "TLC": "TLC.HD.tr",
}


def normalize(name):
    name = re.sub(r"\s*\(\d+p\)", "", name)
    name = re.sub(r"\s*\[[^\]]+\]", "", name)
    return name.strip().casefold()


def main():
    with urlopen(SOURCE_URL, timeout=30) as response:
        content = response.read().decode("utf-8-sig")

    entries = re.split(r"(?m)(?=^#EXTINF:)", content)
    available = {}

    for entry in entries:
        if not entry.startswith("#EXTINF:"):
            continue

        lines = entry.strip().splitlines()
        header = lines[0]

        # Ignore commas inside quoted M3U attributes.
        match = re.match(r'^#EXTINF:(?:[^",]|"[^"]*")*,(.*)$', header)

        if not match:
            continue

        name = normalize(match.group(1))
        available.setdefault(name, lines)

    playlist = [f'#EXTM3U x-tvg-url="{EPG_URL}"']
    found = 0

    for display_name, source_name in CHANNELS.items():
        entry = available.get(normalize(source_name))

        if not entry:
            print(f"[MISSING] {display_name}")
            continue

        header = re.sub(
            r'group-title="[^"]*"',
            'group-title="Ulusal Kanallar"',
            entry[0],
        )

        header = re.sub(
            r'^((?:[^",]|"[^"]*")*),.*$',
            lambda match: f"{match.group(1)},{display_name}",
            header,
        )

        epg_id = EPG_IDS.get(display_name)

        if epg_id:
            header = re.sub(
                r'tvg-id="[^"]*"',
                lambda _: f'tvg-id="{epg_id}"',
                header,
            )

        playlist.extend([header, *entry[1:]])
        found += 1
        print(f"[OK] {display_name}")

    if not found:
        raise RuntimeError("No matching channels found.")

    OUTPUT_FILE.write_text(
        "\n".join(playlist) + "\n",
        encoding="utf-8",
    )

    print(f"\nTotal: {found}/{len(CHANNELS)} channels")
    print(f"Saved: {OUTPUT_FILE}")


if __name__ == "__main__":
    main()
