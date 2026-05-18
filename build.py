"""
Build script — tạo file .exe từ launcher.py + novel_crawler_app.py
Chạy: python build.py
"""

import os
import sys
import subprocess
import shutil
from pathlib import Path

# ─────────────────────────────────────────────
# CONFIG
# ─────────────────────────────────────────────

APP_NAME    = "NovelCrawler"
ENTRY       = "launcher.py"
ICON        = "icon.ico"          # đặt file icon vào cùng thư mục nếu có
DIST_DIR    = Path("dist")
BUILD_DIR   = Path("build")
SPEC_FILE   = Path(f"{APP_NAME}.spec")

# ─────────────────────────────────────────────
# HELPERS
# ─────────────────────────────────────────────

def run(cmd, **kw):
    print(f"\n$ {' '.join(str(c) for c in cmd)}\n")
    result = subprocess.run(cmd, **kw)
    if result.returncode != 0:
        print(f"[ERROR] Command failed with code {result.returncode}")
        sys.exit(1)
    return result


def pip(package):
    run([sys.executable, "-m", "pip", "install", "--quiet", package])


# ─────────────────────────────────────────────
# MAIN
# ─────────────────────────────────────────────

def main():
    print("=" * 60)
    print(f"  Building {APP_NAME}.exe")
    print("=" * 60)

    # ── 1. Install PyInstaller ────────────────────────────────────
    print("\n[1/4] Installing PyInstaller...")
    pip("pyinstaller")

    # ── 2. Clean previous build ──────────────────────────────────
    print("\n[2/4] Cleaning previous build...")
    for d in [DIST_DIR, BUILD_DIR, SPEC_FILE]:
        if Path(d).exists():
            if Path(d).is_dir():
                shutil.rmtree(d)
            else:
                Path(d).unlink()
            print(f"  Removed: {d}")

    # ── 3. Build with PyInstaller ─────────────────────────────────
    print("\n[3/4] Running PyInstaller...")

    # Data files to bundle alongside exe
    data_files = [
        ("novel_crawler_app.py", "."),   # bundle main script
    ]

    # Hidden imports needed at runtime
    hidden_imports = [
        "playwright",
        "playwright.sync_api",
        "bs4",
        "lxml",
        "lxml.etree",
        "lxml.html",
        "ebooklib",
        "ebooklib.epub",
        "tkinter",
        "tkinter.ttk",
        "tkinter.scrolledtext",
        "tkinter.filedialog",
        "tkinter.messagebox",
    ]

    cmd = [
        sys.executable, "-m", "PyInstaller",
        "--onefile",                        # single exe
        "--windowed",                       # no console window
        "--name", APP_NAME,
        "--clean",
    ]

    # Icon
    if Path(ICON).exists():
        cmd += ["--icon", ICON]
    else:
        print(f"  [INFO] No icon.ico found — skipping icon")

    # Data files
    sep = ";" if sys.platform == "win32" else ":"
    for src, dst in data_files:
        if Path(src).exists():
            cmd += ["--add-data", f"{src}{sep}{dst}"]

    # Hidden imports
    for hi in hidden_imports:
        cmd += ["--hidden-import", hi]

    cmd.append(ENTRY)

    run(cmd)

    # ── 4. Result ─────────────────────────────────────────────────
    exe_path = DIST_DIR / f"{APP_NAME}.exe"
    if not exe_path.exists():
        # Linux/Mac no .exe extension
        exe_path = DIST_DIR / APP_NAME

    print("\n" + "=" * 60)
    if exe_path.exists():
        size_mb = exe_path.stat().st_size / 1024 / 1024
        print(f"[DONE] Build successful!")
        print(f"       {exe_path.resolve()}")
        print(f"       Size: {size_mb:.1f} MB")
    else:
        print("[ERROR] Exe not found in dist/")
    print("=" * 60)

    print("""
NOTE: Playwright Chromium (~130MB) is NOT bundled in the exe.
      On first launch, the app will auto-download it.
      Users need internet connection on first run.
""")


if __name__ == "__main__":
    main()
