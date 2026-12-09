import os
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "install_cjk_fonts.sh"

FAKE_SUDO = """#!/usr/bin/env bash
echo "$*" >> "$FAKE_LOG"
if [ "$2" = "install" ]; then
  installs=$(grep -c "apt-get install" "$FAKE_LOG")
  [ "$installs" -ge "$INSTALL_WORKS_ON" ] && exit 0
  echo "E: Unable to locate package fonts-noto-cjk" >&2
  exit 100
fi
exit 0
"""


def run_script(install_works_on: int):
    with tempfile.TemporaryDirectory() as tmp:
        bin_dir = Path(tmp)
        (bin_dir / "sudo").write_text(FAKE_SUDO)
        (bin_dir / "sleep").write_text("#!/usr/bin/env bash\nexit 0\n")
        for name in ("sudo", "sleep"):
            (bin_dir / name).chmod(0o755)
        log = bin_dir / "calls.log"
        log.touch()
        env = dict(os.environ, PATH=f"{bin_dir}:{os.environ['PATH']}", FAKE_LOG=str(log),
                   INSTALL_WORKS_ON=str(install_works_on))
        done = subprocess.run(["bash", str(SCRIPT)], env=env, capture_output=True, text=True, timeout=30)
        return done, log.read_text().splitlines()


class InstallCjkFontsTest(unittest.TestCase):
    def test_a_package_source_that_never_works_does_not_fail_the_run(self):
        done, calls = run_script(install_works_on=99)
        self.assertEqual(done.returncode, 0, "share cards degrade without the font; the feed run must go on")
        self.assertIn("cjk_fonts_installed=false", done.stdout)
        self.assertIn("::warning title=CJK fonts not installed::", done.stdout)
        self.assertEqual(calls.count("apt-get install -y fonts-nanum fonts-noto-cjk"), 3)

    def test_a_source_that_recovers_installs_on_the_retry(self):
        done, calls = run_script(install_works_on=2)
        self.assertEqual(done.returncode, 0)
        self.assertIn("cjk_fonts_installed=true attempt=2", done.stdout)
        self.assertNotIn("::warning", done.stdout)
        self.assertEqual(calls.count("apt-get update"), 2, "the package lists are read again before each try")

    def test_no_workflow_installs_packages_outside_the_script(self):
        for path in sorted((ROOT / ".github" / "workflows").glob("*.yml")):
            with self.subTest(workflow=path.name):
                self.assertNotIn("apt-get install", path.read_text())


if __name__ == "__main__":
    unittest.main()
