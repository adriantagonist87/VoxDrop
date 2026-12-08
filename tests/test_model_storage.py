import hashlib
import os
import plistlib
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from desktop.model_storage import data_directory


class ModelStorageTests(unittest.TestCase):
    def test_installed_and_translocated_mac_use_profile_data(self):
        profile = Path("/Users/test/Library/Application Support/VoxDrop")
        with patch.dict(os.environ, {}, clear=True):
            for folder in ("/Applications/VoxDrop", "/private/tmp/AppTranslocation/UUID/d"):
                resources = Path(folder) / "VoxDrop.app/Contents/Resources"
                self.assertEqual(data_directory(profile, resources), profile / "data")

    def test_isolated_profile_and_explicit_store_remain_independent(self):
        profile = Path(tempfile.gettempdir()) / "voxdrop-trial"
        resources = Path("/Applications/VoxDrop/VoxDrop.app/Contents/Resources")
        with patch.dict(os.environ, {"VOXDROP_PROFILE": str(profile)}, clear=True):
            self.assertEqual(data_directory(profile, resources), profile / "data")
            target = profile / "installation/Modelle"
            with patch.dict(os.environ, {"VOXDROP_MODEL_DATA": str(target)}):
                self.assertEqual(data_directory(profile, resources), target)

    def test_source_and_windows_keep_the_profile_store(self):
        profile = Path(tempfile.gettempdir()) / "voxdrop-user"
        with patch.dict(os.environ, {}, clear=True):
            self.assertEqual(data_directory(profile, Path("source")), profile / "data")

    def test_windows_package_keeps_models_and_cache_beside_executable(self):
        with tempfile.TemporaryDirectory() as temporary:
            app = Path(temporary) / "VoxDrop"
            (app / "windows").mkdir(parents=True)
            (app / "VoxDrop.exe").touch()
            (app / "windows/uv.lock").touch()
            profile = Path(temporary) / "profile"
            with patch("desktop.model_storage.sys.platform", "win32"), patch.dict(
                os.environ, {"VOXDROP_PROFILE": str(profile)}, clear=True
            ):
                self.assertEqual(data_directory(profile, app), app / "Modelle")
                explicit = Path(temporary) / "explicit-model-test"
                with patch.dict(os.environ, {"VOXDROP_MODEL_DATA": str(explicit)}):
                    self.assertEqual(data_directory(profile, app), explicit)


@unittest.skipUnless(sys.platform == "darwin", "macOS installation")
class ModelMigrationTests(unittest.TestCase):
    def test_failed_bundle_replacement_restores_app_and_models(self):
        from macos.install import install

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "Source/VoxDrop.app"
            applications = root / "Applications"
            legacy = applications / "VoxDrop.app"
            profile = root / "profile"
            for bundle, marker in ((source, "new"), (legacy, "old")):
                (bundle / "Contents").mkdir(parents=True)
                (bundle / "Contents/Info.plist").write_bytes(
                    plistlib.dumps({"CFBundleIdentifier": "local.voxdrop"})
                )
                (bundle / "Contents/marker").write_text(marker)
            models = profile / "data"
            models.mkdir(parents=True)
            (models / "weights").write_bytes(b"model")

            def run(*args):
                if str(args[0]) == "/usr/bin/ditto":
                    import shutil
                    self.assertEqual(args[2].parent.parent, applications / "VoxDrop")
                    shutil.copytree(args[1], args[2])
                return ""

            rename = Path.rename

            def fail_new_bundle(path, target):
                if path.name == "VoxDrop.app" and path.parent.name.startswith(".voxdrop-install-"):
                    raise OSError("simulated replacement failure")
                return rename(path, target)

            with (
                patch("macos.install.execute", side_effect=run),
                patch("macos.install.processes", return_value={}),
                patch.object(Path, "rename", fail_new_bundle),
            ):
                with self.assertRaisesRegex(OSError, "simulated replacement"):
                    install(source, applications, profile)
            self.assertEqual((legacy / "Contents/marker").read_text(), "old")
            self.assertFalse(models.is_symlink())
            self.assertEqual((models / "weights").read_bytes(), b"model")

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        base = Path(temporary.name)
        self.old = base / "Applications/VoxDrop/Modelle"
        self.data = base / "profile/data"
        self.relative = Path("models/test")
        self.weights = self.relative / "nested/weights"
        self.config = self.relative / "config"
        manifest = {"test": {"repo": "local/test", "revision": "rev", "files": {
            "nested/weights": "sha256:" + hashlib.sha256(b"model").hexdigest(),
            "config": hashlib.sha256(b"settings").hexdigest(),
        }}}
        self.enterContext(patch("model_inventory.model_specs", return_value=manifest))
        self.put(self.old / self.weights, b"model")
        self.put(self.old / self.config, b"settings")

    @staticmethod
    def put(path, data):
        path.parent.mkdir(exist_ok=True, parents=True)
        path.write_bytes(data)

    def migrate(self):
        from app_upgrade import migrate_model_store
        migrate_model_store(self.data, [self.old])

    def test_migrates_old_installer_link_and_keeps_source_after_local_deletion(self):
        self.data.parent.mkdir()
        self.data.symlink_to(self.old)
        self.migrate()
        self.assertFalse(self.data.is_symlink())
        self.assertEqual((self.data / self.weights).read_bytes(), b"model")
        (self.data / self.weights).unlink()
        self.migrate()
        self.assertFalse((self.data / self.weights).exists())
        self.assertEqual((self.old / self.weights).read_bytes(), b"model")

    def test_repairs_from_verified_snapshot_and_preserves_intact_target(self):
        self.put(self.data / self.config, b"settings")
        inode = (self.data / self.config).stat().st_ino
        self.put(self.data / self.weights, b"damaged target")
        self.put(self.old / self.weights, b"damaged source")
        cache = self.old / "huggingface/hub/models--local--test"
        self.put(cache / "blobs/blob", b"model")
        link = cache / "snapshots/rev/nested/weights"
        link.parent.mkdir(parents=True)
        link.symlink_to("../../../blobs/blob")
        self.migrate()
        self.assertEqual((self.data / self.config).stat().st_ino, inode)
        self.assertEqual((self.data / self.weights).read_bytes(), b"model")
        self.assertEqual((self.old / self.weights).read_bytes(), b"damaged source")

    def test_copy_failure_can_be_retried_without_exposing_partial_file(self):
        self.put(self.data / self.weights, b"previous")
        with patch("shutil.copyfile", side_effect=OSError("disk full")):
            with self.assertRaisesRegex(OSError, "disk full"):
                self.migrate()
        self.assertEqual((self.data / self.weights).read_bytes(), b"previous")
        self.assertEqual((self.old / self.weights).read_bytes(), b"model")
        self.migrate()
        self.assertEqual((self.data / self.weights).read_bytes(), b"model")

    def test_bad_source_is_not_published_or_removed(self):
        self.put(self.old / self.weights, b"truncated")
        self.migrate()
        self.assertFalse((self.data / self.weights).exists())
        self.assertEqual((self.old / self.weights).read_bytes(), b"truncated")
        self.assertEqual((self.data / self.config).read_bytes(), b"settings")

    def test_unrelated_link_is_preserved(self):
        self.data.parent.mkdir()
        self.data.symlink_to(self.old.parent)
        with self.assertRaisesRegex(ValueError, "Unerwartetes Ziel"):
            self.migrate()
        self.assertEqual(self.data.readlink(), self.old.parent)
