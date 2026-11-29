"""Builds the Windows programs with PyInstaller.

python build.py            release: two one-file exe in dist/ and Dota2Helper-windows.zip
python build.py --debug    debug: a folder with the exe and its libraries, the window keeps a console for errors
"""

import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).parent
DIST = ROOT / "dist"
BUILD = ROOT / "build"


def pyinstaller(script, name, *options):
    command = [sys.executable, "-m", "PyInstaller", str(ROOT / script), "--name", name, "--noconfirm", "--clean",
               "--distpath", str(DIST), "--workpath", str(BUILD), "--specpath", str(BUILD), *options]
    print(">", " ".join(command[2:]))
    subprocess.run(command, check=True)


def release():
    common = ["--onefile", "--optimize", "1", "--exclude-module", "pytest"]
    pyinstaller("main.py", "Dota2Helper", "--windowed", *common)
    # the console needs no window, charts or pictures
    no_window = []
    for module in ("tkinter", "matplotlib", "numpy", "PIL"):
        no_window += ["--exclude-module", module]
    pyinstaller("main_console.py", "Dota2Helper-console", "--console", *no_window, *common)
    archive = DIST / "Dota2Helper-windows.zip"
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as zip_file:
        for name in ("Dota2Helper.exe", "Dota2Helper-console.exe"):
            zip_file.write(DIST / name, name)
        zip_file.write(ROOT / "README.md", "README.md")
    print("ready:", archive)


def debug():
    pyinstaller("main.py", "Dota2Helper-debug", "--onedir", "--console")
    print("ready:", DIST / "Dota2Helper-debug")


def main(argv):
    try:
        import PyInstaller  # noqa: F401
    except ImportError:
        print("PyInstaller is missing: python -m pip install pyinstaller")
        return 1
    if DIST.exists():
        shutil.rmtree(DIST)
    if "--debug" in argv:
        debug()
    else:
        release()
    shutil.rmtree(BUILD, ignore_errors=True)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
