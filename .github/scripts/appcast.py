"""Sign the tested DMG and the single-release Sparkle feed on a Mac."""
import os
from pathlib import Path
import subprocess
import sys
from xml.etree import ElementTree as ET

from release import sha256, verify_files
from version import next_info


def sign_feed(directory, info, expected, secret):
    if not secret:
        raise SystemExit("The SPARKLE_PRIVATE_KEY repository secret is required to sign updates.")
    version = info["CFBundleShortVersionString"]
    verify_files(directory, version, expected)
    dmg = directory / f"Kittiwake-{version}-arm64.dmg"
    feed = directory / "appcast.xml"
    repository = "https://github.com/gerin98/kittiwake"
    tag = f"v{version}"

    def sparkle(*args):
        return subprocess.check_output(
            ["/bin/zsh", "macos/sparkle.zsh", "sign_update", "--ed-key-file", "-", *args],
            text=True, input=secret + "\n").strip()

    signature = sparkle("-p", dmg)
    # Check against the public key pinned in the app, even if the secret was changed.
    subprocess.run(["swift", ".github/scripts/verify-update.swift", info["SUPublicEDKey"],
                    signature, dmg], check=True)

    rss = ET.Element("rss", version="2.0", attrib={
        "xmlns:sparkle": "http://www.andymatuschak.org/xml-namespaces/sparkle"})
    channel = ET.SubElement(rss, "channel")
    ET.SubElement(channel, "title").text = "Kittiwake"
    ET.SubElement(channel, "sparkle:bundleIdentifier").text = info["CFBundleIdentifier"]
    item = ET.SubElement(channel, "item")
    ET.SubElement(item, "title").text = f"Kittiwake {version}"
    ET.SubElement(item, "link").text = f"{repository}/releases/tag/{tag}"
    ET.SubElement(item, "sparkle:version").text = info["CFBundleVersion"]
    ET.SubElement(item, "sparkle:shortVersionString").text = version
    ET.SubElement(item, "sparkle:minimumSystemVersion").text = info["LSMinimumSystemVersion"]
    ET.SubElement(item, "enclosure", attrib={
        "url": f"{repository}/releases/download/{tag}/{dmg.name}",
        "length": str(dmg.stat().st_size), "type": "application/octet-stream",
        "sparkle:edSignature": signature})
    ET.indent(rss)
    ET.ElementTree(rss).write(feed, encoding="utf-8", xml_declaration=True)
    sparkle("-p", feed)
    sparkle("--verify", feed)
    return sha256(feed)


if __name__ == "__main__":
    key = os.environ.pop("SPARKLE_PRIVATE_KEY", "").strip()
    digest = sign_feed(Path(sys.argv[1]).resolve(), next_info(), os.environ["DMG_SHA256"], key)
    with open(os.environ["GITHUB_OUTPUT"], "a") as output:
        print(f"sha256={digest}", file=output)
