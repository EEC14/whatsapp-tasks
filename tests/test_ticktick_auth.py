import tempfile
import unittest
from pathlib import Path

from ticktick_auth import code_from, save_env


class TickTickAuthTests(unittest.TestCase):
    def test_code_requires_matching_state(self):
        self.assertEqual(code_from("http://localhost:8080/?code=abc&state=s\n", "s"), "abc")
        for bad in ("http://localhost:8080/?code=abc&state=other", "http://localhost:8080/?state=s", "abc"):
            with self.assertRaises(SystemExit):
                code_from(bad, "s")

    def test_save_env_replaces_only_its_own_line(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / ".env"
            path.write_text("# note\nA=1\nTOKEN=old\nB=2\n")
            save_env("TOKEN", "new", path)
            save_env("C", "3", path)
            self.assertEqual(path.read_text(), "# note\nA=1\nTOKEN=new\nB=2\nC=3\n")


if __name__ == "__main__":
    unittest.main()
