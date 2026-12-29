import ast
import unittest
from pathlib import Path


class Boundary(unittest.TestCase):
    def test_no_framework(self):
        for p in [
            *Path("shared").glob("*.py"),
            *Path("shared/providers").glob("*.py"),
            *Path("gateway").glob("*.py"),
        ]:
            for n in ast.walk(ast.parse(p.read_text())):
                imports = (
                    [x.name for x in n.names]
                    if isinstance(n, ast.Import)
                    else [n.module or ""]
                    if isinstance(n, ast.ImportFrom)
                    else []
                )
                for name in imports:
                    self.assertNotIn(name.split(".")[0], ("pipecat", "livekit"))
