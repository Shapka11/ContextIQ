import hashlib
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts import prepare_review_models as setup


class ModelSetupTests(unittest.TestCase):
    def test_corrupt_download_does_not_replace_installed_file(self):
        with tempfile.TemporaryDirectory() as work:
            folder = Path(work)
            source, installed = folder / "source", folder / "installed"
            source.write_bytes(b"bad")
            installed.write_bytes(b"previous")
            with self.assertRaises(ValueError):
                setup.fetch(source.as_uri(), installed, hashlib.sha256(b"good").hexdigest())
            self.assertEqual(installed.read_bytes(), b"previous")
            self.assertEqual(set(folder.iterdir()), {source, installed})

    def test_cached_install_works_offline(self):
        with tempfile.TemporaryDirectory() as work:
            path = Path(work) / "weights"
            path.write_bytes(b"cached")
            with patch.object(setup, "urlopen", side_effect=AssertionError("network")):
                setup.fetch("unused", path, hashlib.sha256(b"cached").hexdigest())
