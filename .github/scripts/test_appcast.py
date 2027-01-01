"""Exercise Sparkle with an ephemeral signing key and a disposable local feed."""
import base64
from functools import partial
from http.server import HTTPServer, SimpleHTTPRequestHandler
import os
from pathlib import Path
import plistlib
import subprocess
import tempfile
from threading import Thread
from xml.etree import ElementTree as ET

from appcast import sign_feed
from release import sha256
from version import PLIST


def verify(root):
    contents = root / "Probe.app/Contents"
    binary = contents / "MacOS/Probe"
    binary.parent.mkdir(parents=True)
    frameworks = Path("Kittiwake.app/Contents/Frameworks").resolve()
    subprocess.run(["swiftc", "-F", frameworks, "-framework", "Sparkle", "-Xlinker", "-rpath",
                    "-Xlinker", frameworks, ".github/scripts/check-feed.swift", "-o", binary], check=True)
    info = plistlib.loads(PLIST.read_bytes())
    assert info["SURequireSignedFeed"] and info["SURequireFeedBundleIdentifier"]
    assert info["SUVerifyUpdateBeforeExtraction"] and not info["SUAllowsAutomaticUpdates"]
    assert not info["SUEnableAutomaticChecks"]
    assert info["SUFeedURL"] == "https://github.com/gerin98/kittiwake/releases/latest/download/appcast.xml"
    # No production key, GitHub account or real update URL is used in these tests.
    secret = base64.b64encode(os.urandom(32)).decode()
    public = subprocess.check_output(["swift", "-e", """
        import Foundation
        import CryptoKit
        let seed = Data(base64Encoded: readLine()!)!
        let key = try Curve25519.Signing.PrivateKey(rawRepresentation: seed)
        print(key.publicKey.rawRepresentation.base64EncodedString())
    """], text=True, input=secret + "\n").strip()
    info.update(SUPublicEDKey=public, CFBundleShortVersionString="1.10.0", CFBundleVersion="20",
                CFBundleIdentifier="local.kittiwake.update-test", CFBundleExecutable="Probe")
    release = root / "files"
    release.mkdir()
    dmg = release / "Kittiwake-1.10.0-arm64.dmg"
    dmg.write_bytes(b"test image")
    digest = sha256(dmg)
    (release / (dmg.name + ".sha256")).write_text(f"{digest}  {dmg.name}\n")
    feed = release / "appcast.xml"
    assert sign_feed(release, info, digest, secret) == sha256(feed)
    item = ET.parse(feed).find("./channel/item/enclosure")
    assert item.get("url") == f"https://github.com/gerin98/kittiwake/releases/download/v1.10.0/{dmg.name}"
    assert item.get("length") == str(dmg.stat().st_size)
    signature = item.attrib["{http://www.andymatuschak.org/xml-namespaces/sparkle}edSignature"]
    dmg.write_bytes(b"changed")
    invalid = subprocess.run(["swift", ".github/scripts/verify-update.swift", public, signature, dmg],
                             capture_output=True, text=True)
    assert invalid.returncode != 0 and "does not match" in invalid.stderr, invalid

    def check(build, expected, status=0):
        host = dict(info, CFBundleVersion=build, CFBundleShortVersionString="1.9.9",
                    SUFeedURL=f"http://127.0.0.1:{server.server_port}/appcast.xml",
                    NSAppTransportSecurity={"NSAllowsLocalNetworking": True})
        (contents / "Info.plist").write_bytes(plistlib.dumps(host))
        result = subprocess.run([binary], capture_output=True, text=True, timeout=15)
        assert result.returncode == status and expected in result.stdout, result

    with HTTPServer(("127.0.0.1", 0), partial(SimpleHTTPRequestHandler, directory=release)) as server:
        Thread(target=server.serve_forever, daemon=True).start()
        try:
            check("19", f"update 20 {dmg.name}")
            check("20", "current")
            check("21", "current")
            feed.write_bytes(feed.read_bytes().replace(b"Kittiwake</title>", b"Corrupted</title>"))
            # Sparkle reports an invalid appcast signature as SUAppcastParseError.
            # A connection error would instead be SUDownloadError (2001).
            check("19", "rejected 1000 ", 1)
        finally:
            server.shutdown()
    print("Verified Sparkle feed, version ordering and rejection of modified feeds and images.")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        verify(Path(tmp).resolve())
