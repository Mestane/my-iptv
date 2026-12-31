import re
from pathlib import Path
from urllib.request import urlopen

SOURCE_URLS = {
    "tr": "https://iptv-org.github.io/iptv/countries/tr.m3u",
    "us": "https://iptv-org.github.io/iptv/countries/us.m3u",
}
OUTPUT_FILE = Path(__file__).parent / "channels.m3u"
EPG_URL = "https://epgshare01.online/epgshare01/epg_ripper_TR1.xml.gz"

TURKISH_CHANNELS = {
    "Lalegül TV": "Lalegul TV",
    "TRT 1": "TRT 1",
    "ATV": "ATV (Turkiye)",
    "Kanal D": "Kanal D (Turkiye)",
    "Show TV": "Show TV",
    "Star TV": "Star TV (Turkiye)",
    "NOW": "NOW",
    "TV8": "TV8 (Turkiye)",
    "24 TV": "24 TV",
    "Beyaz TV": "Beyaz TV",
    "CNN Türk": "CNN Turk",
    "TRT Haber": "TRT Haber",
    "Habertürk": "Haberturk TV",
    "Haber Global": "Haber Global",
    "NTV": "NTV (Turkiye)",
    "Halk TV": "Halk TV SD",
    "A Haber": "A Haber",
    "TRT Spor": "TRT Spor",
    "TRT Belgesel": "TRT Belgesel",
    "TLC": "TLC",
    "360": "360",
    "A Spor": "A Spor SD",
    "CNBC-e": "CNBC-e",
    "TGRT Haber": "TGRT Haber",
}

FOREIGN_CHANNELS = {
    "NBC WNBC": "NBC WNBC",
    "NBC KNBC": "NBC KNBC",
    "Johnny Carson TV": "Johnny Carson TV",
    "The Graham Norton Show": "The Graham Norton Show",
    "SNL Vault": "SNL Vault",
    "Entertainment Tonight": "Entertainment Tonight",
    "NBC Comedy Vault": "NBC Comedy Vault",
    "MovieSphere": "MovieSphere",
    "Documentary+": "Documentary+",
    "Curiosity NOW EN": "Curiosity NOW EN",
    "NBC News NOW": "NBC News NOW",
}

CHANNELS = {
    **TURKISH_CHANNELS,
    **FOREIGN_CHANNELS,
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
    "360": "360.HD.tr",
    "A Spor": "A.SPOR.HD.tr",
    "TLC": "TLC.HD.tr",
}

CHANNEL_GROUPS = {
    "Ulusal Kanallar": list(TURKISH_CHANNELS),
    "ilyas": [
        "CNBC-e",
        "Habertürk",
        "TRT Spor",
        "TRT 1",
        "Kanal D",
        "Beyaz TV",
        *FOREIGN_CHANNELS,
    ],
}


def normalize(name):
    name = re.sub(r"\s*\(\d+p\)", "", name)
    name = re.sub(r"\s*\[[^\]]+\]", "", name)
    return name.strip().casefold()


def fetch_channels(source_url):
    with urlopen(source_url, timeout=30) as response:
        content = response.read().decode("utf-8-sig")

    entries = re.split(r"(?m)(?=^#EXTINF:)", content)
    available = {}

    for entry in entries:
        if not entry.startswith("#EXTINF:"):
            continue

        lines = entry.strip().splitlines()
        header = lines[0]

        match = re.match(r'^#EXTINF:(?:[^",]|"[^"]*")*,(.*)$', header)

        if not match:
            continue

        name = normalize(match.group(1))
        available.setdefault(name, lines)

    return available


def main():
    available = {
        country: fetch_channels(source_url)
        for country, source_url in SOURCE_URLS.items()
    }

    playlist = [f'#EXTM3U x-tvg-url="{EPG_URL}"']
    found = set()
    total_entries = 0

    for group_name, channel_names in CHANNEL_GROUPS.items():
        print(f"\n--- {group_name} ---")

        for display_name in channel_names:
            country = "tr" if display_name in TURKISH_CHANNELS else "us"
            source_name = CHANNELS[display_name]

            entry = available[country].get(normalize(source_name))

            if not entry:
                print(f"[MISSING] {display_name}")
                continue

            header = re.sub(
                r'group-title="[^"]*"',
                lambda _: f'group-title="{group_name}"',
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

            found.add(display_name)
            total_entries += 1

            print(f"[OK] {display_name}")

    if not found:
        raise RuntimeError("No matching channels found.")

    OUTPUT_FILE.write_text(
        "\n".join(playlist) + "\n",
        encoding="utf-8",
    )

    print(f"\nUnique channels: {len(found)}/{len(CHANNELS)}")
    print(f"Playlist entries: {total_entries}")
    print(f"Saved: {OUTPUT_FILE}")


if __name__ == "__main__":
    main()
