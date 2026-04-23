"""Build a one-file Windows GUI executable with PyInstaller and tag.ico."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys

script_dir = os.path.dirname(os.path.realpath(__file__))
desktop_dir = os.path.join(os.path.expanduser("~"), "Desktop")
icon_path = os.path.join(script_dir, "tag.ico")
entry_script = os.path.join(script_dir, "main.py")
exe_name = "PDFTagger"


def main() -> int:
    if not os.path.isfile(icon_path):
        print(f"Missing icon file: {icon_path}")
        print("Place tag.ico next to exe_builder.py and run again.")
        return 1
    if not os.path.isfile(entry_script):
        print(f"Missing entry script: {entry_script}")
        return 1

    command = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--onefile",
        "--noconsole",
        "--name",
        exe_name,
        "--icon",
        icon_path,
        "--distpath",
        desktop_dir,
        "--workpath",
        os.path.join(script_dir, "build", "pyinstaller_work"),
        "--specpath",
        script_dir,
        "--clean",
        "--collect-all",
        "pymupdf",
        "--hidden-import",
        "pymkup",
        "--hidden-import",
        "fitz",
        entry_script,
    ]

    print("Running:", " ".join(command))
    result = subprocess.run(command, cwd=script_dir, capture_output=True, text=True)
    print(result.stdout)
    if result.returncode != 0:
        print("PyInstaller failed:", result.stderr, sep="\n")
        return result.returncode

    print(f"Build finished. Executable: {os.path.join(desktop_dir, exe_name + '.exe')}")

    work_root = os.path.join(script_dir, "build")
    if os.path.isdir(work_root):
        try:
            shutil.rmtree(work_root)
            print(f"Removed {work_root}")
        except OSError as e:
            print(f"Could not remove {work_root}: {e}")

    spec_file = os.path.join(script_dir, f"{exe_name}.spec")
    if os.path.isfile(spec_file):
        try:
            os.remove(spec_file)
            print(f"Removed {spec_file}")
        except OSError as e:
            print(f"Could not remove {spec_file}: {e}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
