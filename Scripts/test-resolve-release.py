"""Exercise version allocation without creating real GitHub tags."""

import importlib.util
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

spec = importlib.util.spec_from_file_location("release", Path(__file__).with_name("resolve-release.py"))
release = importlib.util.module_from_spec(spec)
spec.loader.exec_module(release)


def pages(*items):
    return json.dumps([[{"name": name, "commit": {"sha": sha}} for name, sha in items]])


class ReleaseTests(unittest.TestCase):
    def test_next_patch_uses_numeric_order_and_ignores_prereleases(self):
        with patch.object(release, "gh", side_effect=[pages(("v1.0.9", "old"), ("v1.0.10", "old"), ("v2.0.0-beta.1", "old")), "{}"] ) as api:
            self.assertEqual(release.reserve_tag("owner/repo", "merged"), "v1.0.11")
            self.assertIn("sha=merged", api.call_args.args)

    def test_rerun_reuses_reserved_tag_even_with_newer_releases(self):
        with patch.object(release, "gh", return_value=pages(("v1.0.11", "merged"), ("v1.0.12", "later"))) as api:
            self.assertEqual(release.reserve_tag("owner/repo", "merged"), "v1.0.11")
            self.assertEqual(api.call_count, 1)

    def test_concurrent_reservation_retries_without_overwriting(self):
        collision = subprocess.CalledProcessError(1, "gh", stderr="Reference already exists (HTTP 422)")
        with patch.object(release, "gh", side_effect=[pages(("v1.0.10", "old")), collision, pages(("v1.0.11", "other")), "{}"]):
            self.assertEqual(release.reserve_tag("owner/repo", "merged"), "v1.0.12")

    def test_permission_failure_is_not_retried(self):
        failure = subprocess.CalledProcessError(1, "gh", stderr="Forbidden (HTTP 403)")
        with patch.object(release, "gh", side_effect=[pages(("v1.0.10", "old")), failure]):
            with self.assertRaises(subprocess.CalledProcessError):
                release.reserve_tag("owner/repo", "merged")

    def test_manual_build_never_reserves_a_tag(self):
        with tempfile.TemporaryDirectory() as folder:
            output = Path(folder) / "outputs"
            with patch.dict(os.environ, GITHUB_EVENT_NAME="workflow_dispatch", MANUAL_VERSION="1.2.0-test", GITHUB_OUTPUT=str(output)), patch.object(release.subprocess, "check_output", return_value="180\n"), patch.object(release, "reserve_tag") as reserve:
                release.main()
                reserve.assert_not_called()
            self.assertEqual(output.read_text(), "version=1.2.0-test\nbuild=180\ntag=\n")

    def test_manual_version_cannot_inject_outputs(self):
        with patch.dict(os.environ, GITHUB_EVENT_NAME="workflow_dispatch", MANUAL_VERSION="1.2.0\ntag=bad"), patch.object(release.subprocess, "check_output", return_value="180\n"):
            with self.assertRaises(ValueError):
                release.main()


if __name__ == "__main__":
    unittest.main()
