"""Exercise the GitHub upload and retry paths offline."""
import hashlib
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import release


class ReleaseTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.directory = Path(tmp.name)
        self.dmg = self.directory / "Kittiwake-1.2.3-arm64.dmg"
        self.dmg.write_bytes(b"image")
        digest = hashlib.sha256(b"image").hexdigest()
        self.checksum = self.directory / (self.dmg.name + ".sha256")
        self.checksum.write_text(f"{digest}  {self.dmg.name}\n")
        self.assets = [{"name": p.name, "state": "uploaded",
                        "digest": "sha256:" + hashlib.sha256(p.read_bytes()).hexdigest()}
                       for p in (self.dmg, self.checksum)]
        self.enterContext(patch.dict(os.environ, GH_REPO="example/kittiwake", GITHUB_SHA="trigger",
                                     DMG_SHA256=digest, APPCAST_SHA256="", TESTED_TREE="tested"))
        self.enterContext(patch.object(release, "next_info", return_value={
            "CFBundleShortVersionString": "1.2.3", "CFBundleVersion": "7"}))
        self.publish = self.enterContext(patch.object(release, "publish", return_value=("v1.2.3", "abc")))
        self.tips = self.enterContext(patch.object(release, "remote_tips", return_value=("trigger", "abc")))
        self.api = self.enterContext(patch.object(release, "api"))
        self.upload = self.enterContext(patch.object(release.subprocess, "run"))
        self.draft = dict(id=1, tag_name="v1.2.3", draft=True, assets=[], body=release.notes(
            "v1.2.3", "7", self.dmg.name, digest, "abc"))
        self.ready = dict(self.draft, assets=self.assets)
        self.live = dict(self.ready, draft=False, html_url="https://example.invalid/release")

    def add_appcast(self):
        self.appcast = self.directory / "appcast.xml"
        data = b"<rss><channel><title>Kittiwake</title></channel></rss>"
        self.appcast.write_bytes(data)
        digest = hashlib.sha256(data).hexdigest()
        os.environ["APPCAST_SHA256"] = digest
        return dict(name=self.appcast.name, state="uploaded", digest="sha256:" + digest)

    def test_upload_and_verify_appcast_with_image_and_checksum(self):
        assets = [*self.assets, self.add_appcast()]
        self.api.side_effect = [[], self.draft, dict(self.ready, assets=assets),
                                dict(self.live, assets=assets)]
        release.release(self.directory)
        self.upload.assert_called_once_with(["gh", "release", "upload", "v1.2.3",
                                             str(self.dmg), str(self.checksum), str(self.appcast)],
                                            check=True)
        self.api.assert_called_with("/1", "PATCH", draft=False, make_latest="true")

    def test_missing_or_tampered_appcast_cannot_create_a_tag(self):
        self.add_appcast()
        self.appcast.unlink()
        with self.assertRaises(SystemExit):
            release.release(self.directory)
        self.appcast.write_bytes(b"other feed")
        with self.assertRaises(SystemExit):
            release.release(self.directory)
        self.publish.assert_not_called()
        self.api.assert_not_called()

    def test_unexpected_appcast_cannot_create_a_tag(self):
        (self.directory / "appcast.xml").write_bytes(b"unverified")
        with self.assertRaises(SystemExit):
            release.release(self.directory)
        self.publish.assert_not_called()
        self.api.assert_not_called()

    def test_missing_unverified_or_incomplete_appcast_stays_a_draft(self):
        feed = self.add_appcast()
        for extra in ([], [dict(feed, digest="wrong")], [dict(feed, state="starter")]):
            with self.subTest(extra=extra):
                current = dict(self.ready, assets=self.assets + extra)
                self.api.side_effect = [[], self.draft, current]
                with self.assertRaisesRegex(SystemExit, "appcast.xml"):
                    release.release(self.directory)
                self.api.assert_called_with("/1")

    def test_publish_only_after_uploading_both_files(self):
        self.api.side_effect = [[], self.draft, self.ready, self.live]
        release.release(self.directory)
        self.publish.assert_called_once_with("tested")
        self.assertTrue(self.api.call_args_list[1].kwargs["draft"])
        self.upload.assert_called_once_with(["gh", "release", "upload", "v1.2.3",
                                             str(self.dmg), str(self.checksum)], check=True)
        self.api.assert_called_with("/1", "PATCH", draft=False, make_latest="true")

    def test_retry_completes_matching_draft_without_replacing_image(self):
        self.api.side_effect = [[dict(self.draft, assets=self.assets[:1])], self.ready, self.live]
        release.release(self.directory)
        self.upload.assert_called_once_with(["gh", "release", "upload", "v1.2.3",
                                             str(self.checksum)], check=True)

    def test_unrelated_draft_is_untouched(self):
        self.api.return_value = [dict(self.draft, body="manual draft")]
        with self.assertRaisesRegex(SystemExit, "unrelated draft"):
            release.release(self.directory)
        self.api.assert_called_once()
        self.upload.assert_not_called()

    def test_published_release_is_untouched(self):
        self.api.return_value = [self.live]
        release.release(self.directory)
        self.api.assert_called_once()
        self.upload.assert_not_called()

    def test_bad_local_files_cannot_create_a_tag(self):
        for path in (self.dmg, self.checksum, self.directory / "extra"):
            original = path.read_bytes() if path.exists() else None
            path.write_bytes(b"unexpected")
            with self.assertRaises(SystemExit):
                release.release(self.directory)
            if original is not None:
                path.write_bytes(original)
        self.publish.assert_not_called()
        self.api.assert_not_called()

    def test_missing_or_corrupt_upload_stays_a_draft(self):
        for assets in (self.assets[:1], [self.assets[0], dict(self.assets[1], digest="wrong")]):
            self.api.side_effect = [[], self.draft, dict(self.draft, assets=assets)]
            with self.assertRaisesRegex(SystemExit, "release asset"):
                release.release(self.directory)
            self.api.assert_called_with("/1")

    def test_superseded_run_skips_github(self):
        self.publish.return_value = None
        release.release(self.directory)
        self.api.assert_not_called()

    def test_new_push_during_upload_prevents_publication(self):
        self.api.side_effect = [[], self.draft]
        self.tips.return_value = ("new", "abc")
        with self.assertRaisesRegex(SystemExit, "changed during upload"):
            release.release(self.directory)
        self.assertEqual(self.api.call_count, 2)

    def test_changed_draft_cannot_be_published(self):
        for change in (dict(tag_name="v2"), dict(draft=False), dict(body=None)):
            self.api.side_effect = [[], self.draft, dict(self.ready, **change)]
            with self.assertRaisesRegex(SystemExit, "unrelated draft"):
                release.release(self.directory)
            self.api.assert_called_with("/1")

    def test_interrupted_upload_does_not_overwrite_placeholder(self):
        empty = dict(self.assets[0], state="starter", size=0, digest=None)
        self.api.return_value = [dict(self.draft, assets=[empty])]
        with self.assertRaisesRegex(SystemExit, "empty placeholder"):
            release.release(self.directory)
        self.api.assert_called_once()
        self.upload.assert_not_called()


if __name__ == "__main__":
    unittest.main()
