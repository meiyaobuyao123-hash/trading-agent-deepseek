"""Only creates synthetic paths under a fresh directory, never writes a pin."""
from pathlib import Path
import tempfile
import unittest
import shutil
import stage_core as stage


class TestBuildCopy(unittest.TestCase):
    def test_replace_only_verified_private_duplicate(self):
        root = Path(__file__).resolve().parents[1]
        frozen = root.parents[1] / 'trading-core/.build/pinned/trade-helper'
        with tempfile.TemporaryDirectory() as name:
            folder = Path(name).resolve()
            duplicate = folder / 'trade-helper'
            stage.clear_build_helper(folder)
            duplicate.write_bytes(b'wrong artifact')
            with self.assertRaises(ValueError):
                stage.clear_build_helper(folder)
            self.assertEqual(duplicate.read_bytes(), b'wrong artifact')
            duplicate.unlink()
            bank = folder / 'frozen-copy'
            shutil.copy2(frozen, bank)
            bank.chmod(0o500)
            duplicate.symlink_to(bank)
            with self.assertRaises(ValueError):
                stage.clear_build_helper(folder)
            duplicate.unlink()
            duplicate.hardlink_to(bank)
            with self.assertRaises(ValueError):
                stage.clear_build_helper(folder)
            duplicate.unlink()
            shutil.copy2(bank, duplicate)
            stage.clear_build_helper(folder)
            self.assertFalse(duplicate.exists())
            self.assertEqual(bank.read_bytes(), frozen.read_bytes())
            self.assertEqual(bank.stat().st_mode & 0o777, 0o500)


if __name__ == '__main__':
    unittest.main()
