"""Verify using the stack's isolated interpreter, without joining a room."""
from pathlib import Path
import subprocess
import unittest


class LiveKitImports(unittest.TestCase):
    def test_imports(self):
        root = Path(__file__).resolve().parents[1]
        python = root / 'stacks/livekit/.venv/bin/python'
        self.assertTrue(python.exists(), 'LiveKit virtual environment is missing')
        result = subprocess.run(
            [str(python), '-B', str(root / 'probes/livekit_imports.py')],
            capture_output=True, timeout=120, cwd=root)
        self.assertEqual(result.returncode, 0, result.stdout.decode())
        self.assertIn(b'"imports": true', result.stdout)
        self.assertIn(b'"vad": true', result.stdout)


if __name__ == '__main__':
    unittest.main()
