"""Synthetic tests only. No recording or trained weights required."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

import numpy as np
import hey_lexi_v2 as trainer


class LexiTests(unittest.TestCase):
    def test_windows(self):
        x = np.arange(12 * 96).reshape(12, 96)
        rows = trainer.windows(x)
        self.assertEqual(rows.shape, (3, 960))
        np.testing.assert_equal(rows[-1], x[2:].ravel())

    def test_fit(self):
        pos = np.ones((6, 4))
        neg = np.zeros((24, 4))
        w, b = trainer.fit(pos, neg)
        self.assertGreater((pos @ w + b).min(), 0)
        self.assertLess((neg @ w + b).max(), 0)

    def test_export(self):
        w = np.arange(960, dtype='<f4')
        data = trainer.model(w, .35)
        self.assertEqual(data[4:8], b'TFL3')
        self.assertIn(w.tobytes(), data)

    def test_private_backup(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            src = home / 'echo/linux-voice-assistant/wakewords/custom/openwakeword'
            src.mkdir(parents=True)
            cmd = ['bash', str(Path(__file__).with_name('backup_lexi.sh'))]
            env = dict(os.environ, HOME=tmp)
            self.assertNotEqual(subprocess.run(cmd, env=env, capture_output=True).returncode, 0)
            files = {'hey_lexi.tflite': b'synthetic', 'hey_lexi.json': b'{}'}
            for name, content in files.items():
                (src / name).write_bytes(content)
            (src / 'unrelated').touch()
            for _ in range(2):
                subprocess.run(cmd, env=env, check=True, capture_output=True)
            copies = list(home.glob('Backups/ECHO/*/SHA256SUMS'))
            self.assertEqual(len(copies), 2)
            for manifest in copies:
                folder = manifest.parent
                self.assertEqual(folder.stat().st_mode & 0o077, 0)
                self.assertEqual({x.name for x in folder.iterdir()}, set(files) | {'SHA256SUMS'})
                for name, content in files.items():
                    self.assertEqual((folder / name).read_bytes(), content)
