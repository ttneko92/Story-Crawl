"""
Novel Crawler Launcher
- Kiểm tra deps bằng importlib (không mở process)
- Cài tất cả package thiếu trong 1 lệnh pip duy nhất
- Tải Playwright Chromium 1 lần duy nhất nếu chưa có
"""

import sys
import os
import subprocess
import importlib
import webbrowser
import tkinter as tk
from tkinter import ttk, messagebox
from pathlib import Path

# ─────────────────────────────────────────────
# PATHS
# ─────────────────────────────────────────────

if getattr(sys, "frozen", False):
    BASE_DIR = Path(sys._MEIPASS)
    APP_DIR  = Path(sys.executable).parent
else:
    BASE_DIR = Path(__file__).parent
    APP_DIR  = BASE_DIR

MAIN_SCRIPT = BASE_DIR / "novel_crawler_app.py"

# ─────────────────────────────────────────────
# PACKAGES  (import_name, pip_name)
# ─────────────────────────────────────────────

PACKAGES = [
    ("playwright",        "playwright"),
    ("bs4",               "beautifulsoup4"),
    ("lxml",              "lxml"),
    ("ebooklib",          "ebooklib"),
    ("playwright_stealth","playwright-stealth"),
]

# ─────────────────────────────────────────────
# SPLASH WINDOW
# ─────────────────────────────────────────────

class Splash:
    BG     = "#0f0f14"
    CARD   = "#1a1a24"
    ACCENT = "#7c6af7"
    TEXT   = "#e8e6f0"
    MUTED  = "#666680"
    FONT   = ("Courier New", 9)

    def __init__(self):
        self.root = tk.Tk()
        self.root.title("Novel Crawler")
        self.root.geometry("460x220")
        self.root.resizable(False, False)
        self.root.configure(bg=self.BG)
        self.root.eval("tk::PlaceWindow . center")
        self.root.attributes("-topmost", True)
        self._build()

    def _build(self):
        tk.Label(self.root, text="◈ NOVEL CRAWLER",
                 bg=self.BG, fg=self.ACCENT,
                 font=("Courier New", 14, "bold")).pack(pady=(18, 2))
        tk.Frame(self.root, bg=self.ACCENT, height=1).pack(fill="x", padx=28, pady=8)
        card = tk.Frame(self.root, bg=self.CARD, padx=18, pady=12)
        card.pack(fill="x", padx=24)
        self._status = tk.StringVar(value="Starting...")
        tk.Label(card, textvariable=self._status,
                 bg=self.CARD, fg=self.TEXT,
                 font=self.FONT, anchor="w").pack(fill="x")
        style = ttk.Style()
        style.theme_use("default")
        style.configure("S.Horizontal.TProgressbar",
                        background=self.ACCENT, troughcolor="#12121a",
                        borderwidth=0, lightcolor=self.ACCENT, darkcolor=self.ACCENT)
        self._bar = ttk.Progressbar(card, style="S.Horizontal.TProgressbar",
                                     mode="indeterminate", length=400)
        self._bar.pack(fill="x", pady=(8, 0))
        self._bar.start(10)
        self._detail = tk.StringVar(value="")
        tk.Label(self.root, textvariable=self._detail,
                 bg=self.BG, fg=self.MUTED,
                 font=("Courier New", 8)).pack(pady=(6, 0))

    def set(self, msg, detail=""):
        self._status.set(msg)
        self._detail.set(detail)
        self.root.update()

    def close(self):
        self._bar.stop()
        self.root.destroy()


# ─────────────────────────────────────────────
# CHECKS  (pure importlib — zero subprocesses)
# ─────────────────────────────────────────────

def get_missing_packages():
    missing = []
    for imp, pip_name in PACKAGES:
        try:
            importlib.import_module(imp)
        except ImportError:
            missing.append((imp, pip_name))
    return missing


def chromium_is_installed():
    candidates = [
        Path.home() / "AppData" / "Local" / "ms-playwright",
        Path.home() / ".cache"   / "ms-playwright",
        Path.home() / "Library"  / "Caches" / "ms-playwright",
    ]
    for p in candidates:
        if p.exists():
            if any(c.is_dir() and "chromium" in c.name.lower() for c in p.iterdir()):
                return True
    return False


# ─────────────────────────────────────────────
# INSTALLS  (each type runs exactly 1 subprocess)
# ─────────────────────────────────────────────

def install_packages(pip_names, splash):
    splash.set(
        f"Installing {len(pip_names)} package(s)...",
        "pip install " + " ".join(pip_names)
    )
    result = subprocess.run(
        [sys.executable, "-m", "pip", "install", "--quiet", "--upgrade"] + pip_names,
        capture_output=True, text=True
    )
    return result.returncode == 0, result.stderr


def install_chromium(splash):
    splash.set(
        "Downloading Playwright Chromium (~130MB)...",
        "First-time setup — please wait"
    )
    result = subprocess.run(
        [sys.executable, "-m", "playwright", "install", "chromium"],
        capture_output=True, text=True
    )
    return result.returncode == 0, result.stderr


# ─────────────────────────────────────────────
# ERROR DIALOG
# ─────────────────────────────────────────────

def show_error(title, body, url=None):
    root = tk.Tk()
    root.withdraw()
    if url:
        ok = messagebox.askokcancel(title, body + "\n\nClick OK to open the download page.")
        if ok:
            webbrowser.open(url)
    else:
        messagebox.showerror(title, body)
    root.destroy()


# ─────────────────────────────────────────────
# MAIN
# ─────────────────────────────────────────────

def main():
    splash = Splash()
    try:
        # 1. Check packages — importlib only, no subprocess
        splash.set("Checking dependencies...")
        missing = get_missing_packages()

        # 2. Install all missing in ONE pip call
        if missing:
            pip_names = [p for _, p in missing]
            ok, err = install_packages(pip_names, splash)
            if not ok:
                splash.close()
                show_error(
                    "Install Failed",
                    f"Could not install: {', '.join(pip_names)}\n\n{err[:300]}\n\n"
                    "Please install Python & pip, then run:\n"
                    f"  pip install {' '.join(pip_names)}",
                    url="https://www.python.org/downloads/"
                )
                sys.exit(1)
            # Verify
            still_missing = get_missing_packages()
            if still_missing:
                splash.close()
                names = [p for _, p in still_missing]
                show_error(
                    "Install Failed",
                    f"Still missing: {', '.join(names)}\n\n"
                    "Try manually:\n  pip install " + " ".join(names),
                    url="https://pip.pypa.io/en/stable/installation/"
                )
                sys.exit(1)

        splash.set("✓ All packages OK")

        # 3. Check Playwright Chromium — folder check only, no subprocess
        splash.set("Checking Playwright Chromium...")
        if not chromium_is_installed():
            ok, err = install_chromium(splash)
            if not ok:
                splash.close()
                show_error(
                    "Chromium Install Failed",
                    "Could not download Playwright Chromium.\n\n"
                    "Run manually:\n  python -m playwright install chromium\n\n"
                    f"Error: {err[:200]}",
                    url="https://playwright.dev/python/docs/intro"
                )
                sys.exit(1)

        splash.set("✓ Ready — launching app...")
        splash.root.update()

        import time; time.sleep(0.3)
        splash.close()

        # 4. Launch main app in same process — no extra window
        import importlib.util
        spec = importlib.util.spec_from_file_location("novel_crawler_app", str(MAIN_SCRIPT))
        mod  = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)

    except Exception as e:
        try:
            splash.close()
        except:
            pass
        import traceback
        show_error("Unexpected Error", f"{e}\n\n{traceback.format_exc()[:400]}")
        sys.exit(1)


if __name__ == "__main__":
    main()
