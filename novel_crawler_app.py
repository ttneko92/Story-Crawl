"""
Novel Crawler Desktop App
- GUI: tkinter
- Crawler: Playwright (bypass captcha)
- Output: EPUB
"""

import os
import re
import time
import random
import socket
import subprocess
import threading
import queue
import sys
from datetime import datetime
from urllib.parse import urljoin, urlparse, parse_qs

# ─────────────────────────────────────────────
# IMPORTS
# ─────────────────────────────────────────────

import tkinter as tk
from tkinter import ttk, filedialog, messagebox, scrolledtext
from bs4 import BeautifulSoup
from playwright.sync_api import sync_playwright
from ebooklib import epub

# Try importing stealth — support both old and new API
try:
    from playwright_stealth import stealth_sync
    HAS_STEALTH = True
    STEALTH_MODE = "sync"
except ImportError:
    try:
        from playwright_stealth import Stealth
        HAS_STEALTH = True
        STEALTH_MODE = "class"
    except ImportError:
        HAS_STEALTH = False
        STEALTH_MODE = None

# ─────────────────────────────────────────────
# CONFIG
# ─────────────────────────────────────────────

REQUEST_TIMEOUT = 120000
DEBUG_PORT = 9222
MIN_DELAY = 0.3
MAX_DELAY = 0.8

CHROME_PATHS = [
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    "/usr/bin/google-chrome",
    "/usr/bin/chromium-browser",
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
]

USER_DATA_DIR = os.path.join(os.path.expanduser("~"), ".chrome-novel-debug")

# ─────────────────────────────────────────────
# CRAWLER ENGINE
# ─────────────────────────────────────────────

class NovelCrawler:
    def __init__(self, log_callback, progress_callback):
        self.log = log_callback
        self.set_progress = progress_callback
        self.playwright = None
        self.browser = None
        self.context = None
        self.page = None
        self.stop_flag = False
        self._use_cdp = False

    def random_delay(self):
        time.sleep(random.uniform(MIN_DELAY, MAX_DELAY))

    def is_port_open(self, port):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.settimeout(1)
            return s.connect_ex(("127.0.0.1", port)) == 0

    def find_chrome(self):
        for p in CHROME_PATHS:
            if os.path.exists(p):
                return p
        return None

    def start(self):
        self.playwright = sync_playwright().start()
        chrome_path = self.find_chrome()

        if chrome_path and not self.is_port_open(DEBUG_PORT):
            self.log(f"[CHROME] Launching debug mode: {chrome_path}")
            os.makedirs(USER_DATA_DIR, exist_ok=True)
            subprocess.Popen([
                chrome_path,
                f"--remote-debugging-port={DEBUG_PORT}",
                f"--user-data-dir={USER_DATA_DIR}",
                "--no-first-run",
                "--disable-default-apps",
            ])
            for _ in range(15):
                if self.is_port_open(DEBUG_PORT):
                    break
                time.sleep(1)

        if self.is_port_open(DEBUG_PORT):
            try:
                self.browser = self.playwright.chromium.connect_over_cdp(
                    f"http://127.0.0.1:{DEBUG_PORT}"
                )
                self.context = self.browser.contexts[0]
                self._use_cdp = True
                self.log("[OK] Connected to existing Chrome (CDP)")
            except Exception as e:
                self.log(f"[CDP FAIL] {e} — falling back to Playwright Chromium")
                self._use_cdp = False

        if not self._use_cdp:
            self.log("[CHROME] Launching Playwright Chromium...")
            self.browser = self.playwright.chromium.launch(
                headless=False,
                args=["--disable-blink-features=AutomationControlled"]
            )
            self.context = self.browser.new_context(
                user_agent=(
                    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) "
                    "Chrome/124.0.0.0 Safari/537.36"
                )
            )

        self.page = self.context.new_page()
        self.page.set_default_timeout(REQUEST_TIMEOUT)

        # Apply playwright-stealth if available (hides navigator.webdriver etc.)
        if HAS_STEALTH:
            try:
                if STEALTH_MODE == "sync":
                    stealth_sync(self.page)
                elif STEALTH_MODE == "class":
                    stealth = Stealth()
                    stealth.apply_stealth_sync(self.page)
                self.log("[OK] Stealth mode active")
            except Exception as e:
                self.log(f"[WARN] Stealth apply failed: {e}")
        else:
            self.log("[WARN] playwright-stealth not installed — running without stealth")

        # Stealth init scripts — ẩn các dấu hiệu automation
        self.page.add_init_script("""
            // Ẩn window.open popup
            window.open = () => null;

            // Ẩn navigator.webdriver
            Object.defineProperty(navigator, 'webdriver', {
                get: () => undefined,
                configurable: true
            });

            // Fake plugins (browser thật có plugins, headless không có)
            Object.defineProperty(navigator, 'plugins', {
                get: () => [
                    {filename: 'internal-pdf-viewer'},
                    {filename: 'mhjfbmdgcfjbbpaeojofohoefgiehjai'},
                    {filename: 'internal-nacl-plugin'},
                ],
                configurable: true
            });

            // Fake languages
            Object.defineProperty(navigator, 'languages', {
                get: () => ['en-US', 'en'],
                configurable: true
            });

            // Fake chrome object (headless thiếu cái này)
            if (!window.chrome) {
                window.chrome = {
                    runtime: {},
                    loadTimes: function() {},
                    csi: function() {},
                    app: {}
                };
            }

            // Ẩn automation props trong permissions
            const originalQuery = window.navigator.permissions.query;
            window.navigator.permissions.query = (parameters) =>
                parameters.name === 'notifications'
                    ? Promise.resolve({ state: Notification.permission })
                    : originalQuery(parameters);
        """)

        # Block ad/redirect domains at network level
        def block_ads(route, request):
            url = request.url.lower()
            blocked_patterns = [
                "routhskabaka", "doubleclick", "googlesyndication",
                "adservice", "pagead", "popads", "popcash",
                "exoclick", "trafficjunky", "juicyads",
            ]
            if any(p in url for p in blocked_patterns):
                route.abort()
            else:
                route.continue_()

        self.page.route("**/*", block_ads)

        # Block navigation away from empirenovel.com
        def on_request(request):
            if request.is_navigation_request():
                req_url = request.url.lower()
                if req_url.startswith("http") and "empirenovel.com" not in req_url:
                    try:
                        request.abort()
                    except:
                        pass

        def close_popup(new_page):
            try:
                new_page.close()
            except:
                pass

        self.context.on("page", close_popup)

    def stop(self):
        try:
            if self.browser:
                self.browser.close()
        except:
            pass
        try:
            if self.playwright:
                self.playwright.stop()
        except:
            pass

    def is_captcha(self, html):
        html_l = html.lower()
        markers = [
            "checking your browser",
            "cf-turnstile",
            "verify you are human",
            "challenge-platform",
            "g-recaptcha",
            "h-captcha",
            "just a moment",
            "attention required",
        ]
        return any(m in html_l for m in markers)

    def wait_captcha(self):
        self.log("[CAPTCHA] Detected! Please solve manually in browser...")
        for _ in range(120):
            if self.stop_flag:
                raise Exception("Stopped by user")
            html = self.page.content()
            if not self.is_captcha(html):
                self.log("[OK] Captcha solved!")
                return html
            time.sleep(1)
        raise Exception("Captcha timeout")

    def _is_off_domain(self, url):
        """Return True if the current page has been redirected away from target domain."""
        current = self.page.url.lower()
        return current.startswith("http") and "empirenovel.com" not in current

    def get_html(self, url, max_retries=4):
        for attempt in range(1, max_retries + 1):
            try:
                self.log(f"[OPEN] {url}" + (f" (retry {attempt})" if attempt > 1 else ""))
                try:
                    self.page.goto(
                        url,
                        wait_until="domcontentloaded",
                        timeout=REQUEST_TIMEOUT
                    )
                except Exception as nav_err:
                    err_str = str(nav_err)
                    # ERR_ABORTED or navigation interrupted — check if we're on a redirect
                    if "ERR_ABORTED" in err_str or "interrupted by another navigation" in err_str:
                        self.log(f"[WARN] Navigation aborted/redirected, recovering...")
                        time.sleep(1)
                        # Force navigate back to target
                        try:
                            self.page.goto(url, wait_until="domcontentloaded", timeout=REQUEST_TIMEOUT)
                        except:
                            pass
                    else:
                        raise

                # If we ended up off-domain, navigate back
                if self._is_off_domain(url):
                    self.log(f"[WARN] Redirected to {self.page.url[:60]}... — forcing back")
                    time.sleep(0.5)
                    self.page.goto(url, wait_until="domcontentloaded", timeout=REQUEST_TIMEOUT)

                self.random_delay()

                try:
                    self.page.wait_for_selector("#read-novel", timeout=8000)
                except:
                    pass

                html = self.page.content()

                if self.is_captcha(html):
                    html = self.wait_captcha()

                # Final domain check after captcha/wait
                if self._is_off_domain(url):
                    raise Exception(f"Still off-domain after recovery: {self.page.url[:80]}")

                return html

            except Exception as e:
                err_str = str(e)
                if attempt < max_retries:
                    wait = attempt * 1.5
                    self.log(f"[RETRY {attempt}/{max_retries-1}] {err_str[:120]} — waiting {wait:.1f}s")
                    time.sleep(wait)
                else:
                    raise Exception(f"Failed after {max_retries} attempts: {err_str[:200]}")

    def get_total_pages(self, novel_base_url):
        """Auto-detect total pages from pagination"""
        html = self.get_html(f"{novel_base_url}?page=1")
        soup = BeautifulSoup(html, "lxml")
        max_page = 1
        # Look for pagination links
        for a in soup.find_all("a", href=True):
            href = a.get("href", "")
            m = re.search(r"[?&]page=(\d+)", href)
            if m:
                p = int(m.group(1))
                if p > max_page:
                    max_page = p
        # Also check text like "Page 1 of 10"
        text = soup.get_text()
        m = re.search(r"page\s+\d+\s+of\s+(\d+)", text, re.I)
        if m:
            candidate = int(m.group(1))
            if candidate > max_page:
                max_page = candidate
        return max_page, html

    def get_page_chapters(self, novel_base_url, page_num, cached_html=None):
        if cached_html and page_num == 1:
            html = cached_html
        else:
            html = self.get_html(f"{novel_base_url}?page={page_num}")
        soup = BeautifulSoup(html, "lxml")
        links = []
        for a in soup.find_all("a", href=True):
            href = a["href"]
            if re.search(r"/novel/.+/\d+$", href):
                full = urljoin(novel_base_url, href)
                if full not in links:
                    links.append(full)
        links = sorted(links, key=lambda x: int(x.rstrip("/").split("/")[-1]))
        return links

    def parse_chapter(self, url):
        html = self.get_html(url)
        soup = BeautifulSoup(html, "lxml")

        # Title
        title_tag = soup.find(["h1", "h2"])
        title = title_tag.get_text(strip=True) if title_tag else f"Chapter {url.split('/')[-1]}"

        chapter_num = url.rstrip("/").split("/")[-1]

        # Content
        content_div = soup.select_one("#read-novel")
        if not content_div:
            # Fallback: try common selectors
            for sel in [".chapter-content", ".content", "article", "main"]:
                content_div = soup.select_one(sel)
                if content_div:
                    break

        if not content_div:
            raise Exception(f"Content div not found for {url}")

        for tag in content_div.find_all(["script", "style", "iframe", "ins", "button", "svg", "noscript", "aside", "nav"]):
            tag.decompose()

        lines = []
        seen = set()
        for p in content_div.find_all(["p", "div"]):
            # Skip nested divs that contain other divs (structural)
            if p.find("div") and p.name == "div":
                continue
            text = p.get_text(" ", strip=True)
            if not text or len(text) < 3:
                continue
            if text not in seen:
                seen.add(text)
                lines.append(text)

        return {
            "chapter_number": chapter_num,
            "title": title,
            "lines": lines,
        }


# ─────────────────────────────────────────────
# EPUB BUILDER
# ─────────────────────────────────────────────

def build_epub(novel_title, chapters_data, output_path):
    book = epub.EpubBook()
    book.set_title(novel_title)
    book.set_language("en")
    book.set_identifier(f"novel-{int(time.time())}")

    style = """
body { font-family: Georgia, serif; line-height: 1.8; margin: 2em; }
h1, h2 { font-family: 'Times New Roman', serif; }
p { margin: 0.8em 0; text-indent: 1.5em; }
.chapter-title { font-size: 1.4em; font-weight: bold; margin-bottom: 1.5em; border-bottom: 1px solid #ccc; padding-bottom: 0.5em; }
"""
    css = epub.EpubItem(uid="style", file_name="style.css", media_type="text/css", content=style)
    book.add_item(css)

    epub_chapters = []
    toc = []

    for idx, ch in enumerate(chapters_data):
        chnum = ch["chapter_number"]
        title = ch["title"]
        lines = ch["lines"]

        def esc(s):
            return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")

        safe_title = esc(title)
        paragraphs = "".join(f"<p>{esc(line)}</p>\n" for line in lines)

        content_str = (
            "<?xml version='1.0' encoding='utf-8'?>\n"
            "<html xmlns=\"http://www.w3.org/1999/xhtml\">\n"
            "<head>\n"
            f"  <title>{safe_title}</title>\n"
            "  <link rel=\"stylesheet\" type=\"text/css\" href=\"style.css\"/>\n"
            "</head>\n"
            "<body>\n"
            f"  <h2 class=\"chapter-title\">{safe_title}</h2>\n"
            f"  {paragraphs}"
            "</body>\n"
            "</html>"
        )

        ch_item = epub.EpubHtml(
            title=title,
            file_name=f"chap_{chnum.zfill(4)}.xhtml",
            lang="en",
            media_type="application/xhtml+xml",
        )
        # Set as bytes to bypass ebooklib lxml empty-body parse error
        ch_item.content = content_str.encode("utf-8")
        ch_item.add_item(css)
        book.add_item(ch_item)
        epub_chapters.append(ch_item)
        toc.append(epub.Link(f"chap_{chnum.zfill(4)}.xhtml", title, f"chap{chnum}"))

    book.toc = toc
    book.spine = ["nav"] + epub_chapters
    book.add_item(epub.EpubNcx())
    book.add_item(epub.EpubNav())

    epub.write_epub(output_path, book)
    return output_path


# ─────────────────────────────────────────────
# TXT BUILDER
# ─────────────────────────────────────────────

def build_txt(novel_title, chapters_data, output_path):
    lines = []
    lines.append("=" * 70)
    lines.append(f"  {novel_title.upper()}")
    lines.append("=" * 70)
    lines.append("")

    for ch in chapters_data:
        lines.append("")
        lines.append("─" * 70)
        lines.append(f"  Chapter {ch['chapter_number']}: {ch['title']}")
        lines.append("─" * 70)
        lines.append("")
        for para in ch["lines"]:
            lines.append(para)
            lines.append("")

    with open(output_path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    return output_path


# ─────────────────────────────────────────────
# GUI APP
# ─────────────────────────────────────────────

class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("📚 Novel Crawler — EPUB Exporter")
        self.geometry("900x680")
        self.minsize(750, 550)
        self.configure(bg="#0f0f14")
        self.resizable(True, True)

        self._log_queue = queue.Queue()
        self._crawler_thread = None
        self._crawler = None
        self._running = False
        self._chapters_data = []

        self._build_ui()
        self._poll_log()

    # ─── UI BUILD ───────────────────────────────

    def _build_ui(self):
        BG = "#0f0f14"
        CARD = "#1a1a24"
        ACCENT = "#7c6af7"
        ACCENT2 = "#f7916a"
        TEXT = "#e8e6f0"
        MUTED = "#666680"
        INPUT_BG = "#12121a"

        # Fonts
        FONT_TITLE = ("Courier New", 11, "bold")
        FONT_LABEL = ("Courier New", 9)
        FONT_MONO = ("Courier New", 9)

        # ── Header
        header = tk.Frame(self, bg=BG, pady=12)
        header.pack(fill="x", padx=20)
        tk.Label(header, text="◈ NOVEL CRAWLER", bg=BG, fg=ACCENT,
                 font=("Courier New", 16, "bold")).pack(side="left")
        tk.Label(header, text="  epub exporter", bg=BG, fg=MUTED,
                 font=("Courier New", 9)).pack(side="left", pady=4)

        sep = tk.Frame(self, bg=ACCENT, height=1)
        sep.pack(fill="x", padx=20)

        # ── Input card
        card = tk.Frame(self, bg=CARD, padx=20, pady=16)
        card.pack(fill="x", padx=20, pady=(14, 0))

        # URL row
        url_row = tk.Frame(card, bg=CARD)
        url_row.pack(fill="x", pady=(0, 8))
        tk.Label(url_row, text="SOURCE URL", bg=CARD, fg=MUTED,
                 font=FONT_LABEL).pack(anchor="w")
        self._url_var = tk.StringVar(value="https://www.empirenovel.com/novel/would-you-mind-if-i-play?page=1")
        url_entry = tk.Entry(url_row, textvariable=self._url_var, bg=INPUT_BG,
                             fg=TEXT, insertbackground=ACCENT, relief="flat",
                             font=FONT_MONO, bd=0)
        url_entry.pack(fill="x", pady=(4, 0), ipady=6)
        tk.Frame(url_row, bg=ACCENT, height=1).pack(fill="x")

        # Pages row
        pages_row = tk.Frame(card, bg=CARD)
        pages_row.pack(fill="x", pady=(8, 0))

        left_col = tk.Frame(pages_row, bg=CARD)
        left_col.pack(side="left", fill="x", expand=True, padx=(0, 16))

        tk.Label(left_col, text="TOTAL PAGES  (0 = auto-detect)", bg=CARD, fg=MUTED,
                 font=FONT_LABEL).pack(anchor="w")
        self._pages_var = tk.StringVar(value="0")
        pages_entry = tk.Entry(left_col, textvariable=self._pages_var, bg=INPUT_BG,
                               fg=TEXT, insertbackground=ACCENT, relief="flat",
                               font=FONT_MONO, bd=0, width=8)
        pages_entry.pack(anchor="w", pady=(4, 0), ipady=6)
        tk.Frame(left_col, bg=ACCENT, height=1).pack(fill="x")

        right_col = tk.Frame(pages_row, bg=CARD)
        right_col.pack(side="left", fill="x", expand=True)
        tk.Label(right_col, text="OUTPUT FOLDER", bg=CARD, fg=MUTED,
                 font=FONT_LABEL).pack(anchor="w")

        out_row = tk.Frame(right_col, bg=CARD)
        out_row.pack(fill="x", pady=(4, 0))
        self._out_var = tk.StringVar(value=os.path.join(os.path.expanduser("~"), "Desktop"))
        out_entry = tk.Entry(out_row, textvariable=self._out_var, bg=INPUT_BG,
                             fg=TEXT, insertbackground=ACCENT, relief="flat",
                             font=FONT_MONO, bd=0)
        out_entry.pack(side="left", fill="x", expand=True, ipady=6)
        tk.Button(out_row, text="…", bg=ACCENT, fg="white", relief="flat",
                  font=FONT_LABEL, command=self._browse_out,
                  cursor="hand2", padx=8).pack(side="left", padx=(4, 0))
        tk.Frame(right_col, bg=ACCENT, height=1).pack(fill="x")

        # ── Page range row
        range_row = tk.Frame(card, bg=CARD)
        range_row.pack(fill="x", pady=(12, 0))

        tk.Label(range_row, text="PAGE RANGE  (để trống = lấy tất cả)",
                 bg=CARD, fg=MUTED, font=FONT_LABEL).pack(anchor="w")
        range_inner = tk.Frame(range_row, bg=CARD)
        range_inner.pack(fill="x", pady=(4, 0))

        tk.Label(range_inner, text="Từ page", bg=CARD, fg=MUTED,
                 font=FONT_LABEL).pack(side="left")
        self._page_from_var = tk.StringVar(value="")
        tk.Entry(range_inner, textvariable=self._page_from_var, bg=INPUT_BG,
                 fg=TEXT, insertbackground=ACCENT, relief="flat",
                 font=FONT_MONO, bd=0, width=5).pack(side="left", ipady=5, padx=(4, 0))
        tk.Frame(range_inner, bg=ACCENT, width=1, height=20).pack(side="left", padx=8)

        tk.Label(range_inner, text="Đến page", bg=CARD, fg=MUTED,
                 font=FONT_LABEL).pack(side="left")
        self._page_to_var = tk.StringVar(value="")
        tk.Entry(range_inner, textvariable=self._page_to_var, bg=INPUT_BG,
                 fg=TEXT, insertbackground=ACCENT, relief="flat",
                 font=FONT_MONO, bd=0, width=5).pack(side="left", ipady=5, padx=(4, 0))

        tk.Frame(range_inner, bg=MUTED, width=1, height=20).pack(side="left", padx=16)

        tk.Label(range_inner, text="Tách file mỗi", bg=CARD, fg=MUTED,
                 font=FONT_LABEL).pack(side="left")
        self._split_var = tk.StringVar(value="")
        tk.Entry(range_inner, textvariable=self._split_var, bg=INPUT_BG,
                 fg=TEXT, insertbackground=ACCENT, relief="flat",
                 font=FONT_MONO, bd=0, width=6).pack(side="left", ipady=5, padx=(4, 0))
        tk.Label(range_inner, text="chap  (để trống = 1 file)", bg=CARD, fg=MUTED,
                 font=FONT_LABEL).pack(side="left", padx=(4, 0))

        # ── Progress
        prog_frame = tk.Frame(self, bg=BG, padx=20)
        prog_frame.pack(fill="x", pady=(12, 0))

        prog_top = tk.Frame(prog_frame, bg=BG)
        prog_top.pack(fill="x")
        self._status_var = tk.StringVar(value="Ready")
        tk.Label(prog_top, textvariable=self._status_var, bg=BG, fg=MUTED,
                 font=FONT_LABEL).pack(side="left")
        self._stats_var = tk.StringVar(value="")
        tk.Label(prog_top, textvariable=self._stats_var, bg=BG, fg=ACCENT2,
                 font=FONT_LABEL).pack(side="right")

        style = ttk.Style()
        style.theme_use("default")
        style.configure("N.Horizontal.TProgressbar",
                        background=ACCENT, troughcolor=CARD,
                        borderwidth=0, lightcolor=ACCENT, darkcolor=ACCENT)
        self._progress = ttk.Progressbar(prog_frame, style="N.Horizontal.TProgressbar",
                                          mode="determinate", length=860)
        self._progress.pack(fill="x", pady=(4, 0))

        # ── Log area
        log_frame = tk.Frame(self, bg=CARD, padx=4, pady=4)
        log_frame.pack(fill="both", expand=True, padx=20, pady=(10, 0))

        self._log_box = scrolledtext.ScrolledText(
            log_frame, bg="#0a0a10", fg="#a0e8a0",
            font=FONT_MONO, relief="flat", bd=0,
            state="disabled", wrap="word",
            selectbackground=ACCENT
        )
        self._log_box.pack(fill="both", expand=True)

        # Tag colors
        self._log_box.tag_config("ok", foreground="#6af794")
        self._log_box.tag_config("err", foreground="#f76a6a")
        self._log_box.tag_config("warn", foreground="#f7d06a")
        self._log_box.tag_config("info", foreground="#6ab4f7")
        self._log_box.tag_config("dim", foreground="#555570")

        # ── Buttons
        btn_row = tk.Frame(self, bg=BG, pady=12)
        btn_row.pack(fill="x", padx=20)

        self._start_btn = tk.Button(
            btn_row, text="▶  START CRAWL", bg=ACCENT, fg="white",
            font=("Courier New", 10, "bold"), relief="flat",
            padx=20, pady=8, cursor="hand2",
            command=self._start_crawl, activebackground="#6050e0"
        )
        self._start_btn.pack(side="left")

        self._stop_btn = tk.Button(
            btn_row, text="■  STOP", bg="#3a1a1a", fg="#f76a6a",
            font=("Courier New", 10, "bold"), relief="flat",
            padx=20, pady=8, cursor="hand2",
            command=self._stop_crawl, state="disabled",
            activebackground="#4a2020"
        )
        self._stop_btn.pack(side="left", padx=(8, 0))

        self._clear_btn = tk.Button(
            btn_row, text="⌫  CLEAR LOG", bg=CARD, fg=MUTED,
            font=("Courier New", 9), relief="flat",
            padx=16, pady=8, cursor="hand2",
            command=self._clear_log
        )
        self._clear_btn.pack(side="right")

    def _browse_out(self):
        folder = filedialog.askdirectory(initialdir=self._out_var.get())
        if folder:
            self._out_var.set(folder)

    # ─── LOGGING ────────────────────────────────

    def _append_log(self, msg, tag=""):
        ts = datetime.now().strftime("%H:%M:%S")
        line = f"[{ts}] {msg}\n"
        self._log_box.configure(state="normal")
        self._log_box.insert("end", line, tag)
        self._log_box.see("end")
        self._log_box.configure(state="disabled")

    def _poll_log(self):
        try:
            while True:
                item = self._log_queue.get_nowait()
                msg = item.get("msg", "")
                tag = item.get("tag", "")
                self._append_log(msg, tag)
        except queue.Empty:
            pass
        self.after(80, self._poll_log)

    def _log(self, msg):
        tag = ""
        m = msg.upper()
        if "[OK]" in m or "[SUCCESS]" in m or "[DONE]" in m:
            tag = "ok"
        elif "[FAIL]" in m or "[ERROR]" in m or "[CAPTCHA]" in m:
            tag = "err"
        elif "[WARN]" in m or "[WAIT]" in m:
            tag = "warn"
        elif "[OPEN]" in m or "[PAGE]" in m:
            tag = "info"
        elif "===" in msg:
            tag = "dim"
        self._log_queue.put({"msg": msg, "tag": tag})

    def _clear_log(self):
        self._log_box.configure(state="normal")
        self._log_box.delete("1.0", "end")
        self._log_box.configure(state="disabled")

    # ─── CONTROLS ───────────────────────────────

    def _set_progress(self, val, total, status=""):
        pct = int((val / total * 100)) if total else 0
        self._progress["value"] = pct
        self._stats_var.set(f"{val}/{total} chapters")
        if status:
            self._status_var.set(status)

    def _start_crawl(self):
        url = self._url_var.get().strip()
        if not url:
            messagebox.showerror("Error", "Please enter a source URL")
            return
        out_dir = self._out_var.get().strip()
        if not out_dir:
            messagebox.showerror("Error", "Please choose output folder")
            return

        pages_input = self._pages_var.get().strip()
        try:
            pages_hint = int(pages_input)
        except:
            pages_hint = 0

        try:
            page_from = int(self._page_from_var.get().strip()) if self._page_from_var.get().strip() else None
        except:
            page_from = None
        try:
            page_to = int(self._page_to_var.get().strip()) if self._page_to_var.get().strip() else None
        except:
            page_to = None
        try:
            split_every = int(self._split_var.get().strip()) if self._split_var.get().strip() else 0
        except:
            split_every = 0

        if page_from and page_to and page_from > page_to:
            messagebox.showerror("Error", "Page bắt đầu phải nhỏ hơn page kết thúc")
            return

        self._start_btn.configure(state="disabled")
        self._stop_btn.configure(state="normal")
        self._running = True
        self._chapters_data = []
        self._progress["value"] = 0
        self._stats_var.set("")
        self._status_var.set("Starting...")

        self._crawler_thread = threading.Thread(
            target=self._crawl_worker,
            args=(url, pages_hint, out_dir, page_from, page_to, split_every),
            daemon=True
        )
        self._crawler_thread.start()

    def _stop_crawl(self):
        if self._crawler:
            self._crawler.stop_flag = True
        self._running = False
        self._log("[STOP] Stopping...")
        self._start_btn.configure(state="normal")
        self._stop_btn.configure(state="disabled")
        self._status_var.set("Stopped")

    # ─── CRAWL WORKER (thread) ───────────────────

    def _crawl_worker(self, source_url, pages_hint, out_dir, page_from=None, page_to=None, split_every=0):
        try:
            # Normalize URL — strip query params to get base novel url
            parsed = urlparse(source_url)
            novel_base = f"{parsed.scheme}://{parsed.netloc}{parsed.path.rstrip('/')}"
            # Detect novel title from slug
            slug = parsed.path.strip("/").split("/")[-1]
            novel_title = slug.replace("-", " ").title()

            self._log(f"[START] Novel: {novel_title}")
            self._log(f"[URL] {novel_base}")

            # Init crawler
            self._crawler = NovelCrawler(
                log_callback=self._log,
                progress_callback=self._set_progress
            )
            self._crawler.start()

            if self._crawler.stop_flag:
                return

            # Detect total pages
            if pages_hint > 0:
                total_pages = pages_hint
                first_html = None
                self._log(f"[PAGES] Using manual input: {total_pages} pages")
            else:
                self._log("[PAGES] Auto-detecting total pages...")
                self._status_var.set("Detecting pages...")
                total_pages, first_html = self._crawler.get_total_pages(novel_base)
                self._log(f"[PAGES] Detected: {total_pages} pages")

            # Apply page range filter
            scan_from = max(1, page_from) if page_from else 1
            scan_to   = min(total_pages, page_to) if page_to else total_pages
            if page_from or page_to:
                self._log(f"[RANGE] Chỉ lấy page {scan_from} → {scan_to} (tổng {total_pages} pages)")

            # Collect chapter links — scan only pages in range
            self._log("=" * 50)
            self._log(f"[SCAN] Scanning pages {scan_from}–{scan_to}...")
            page_map = {}
            for p in range(scan_from, scan_to + 1):
                if self._crawler.stop_flag:
                    break
                self._status_var.set(f"Scanning page {p}/{scan_to}...")
                cached = first_html if p == 1 else None
                links = self._crawler.get_page_chapters(novel_base, p, cached)
                page_map[p] = links
                self._log(f"[PAGE {p}/{scan_to}] Found {len(links)} chapters")
                if p < scan_to:
                    self._crawler.random_delay()

            # Flatten — page N→1 (reversed), chap asc within each page
            all_links_ordered = []
            seen_links = set()
            for p in range(scan_from, scan_to + 1):
                for lnk in page_map.get(p, []):
                    if lnk not in seen_links:
                        seen_links.add(lnk)
                        all_links_ordered.append(lnk)

            self._log("=" * 50)
            self._log(f"[TOTAL] {len(all_links_ordered)} chapters found")
            self._log("[ORDER] Crawling: page N→1, chap nhỏ→lớn trong mỗi page")

            if not all_links_ordered:
                self._log("[ERROR] No chapters found! Check URL or page range.")
                self._finish()
                return

            total_chaps = len(all_links_ordered)

            # Build crawl queue: page N→1, chap asc within each page
            crawl_queue_dedup = []
            seen_q = set()
            for p in range(scan_to, scan_from - 1, -1):
                for lnk in page_map.get(p, []):
                    if lnk not in seen_q:
                        seen_q.add(lnk)
                        crawl_queue_dedup.append(lnk)

            # Crawl chapters
            success = 0
            failed = 0
            chapters_data = []

            for idx, link in enumerate(crawl_queue_dedup, 1):
                if self._crawler.stop_flag:
                    break

                self._status_var.set(f"Crawling {idx}/{total_chaps}")
                self.after(0, self._set_progress, idx, total_chaps, f"Crawling {idx}/{total_chaps}")

                try:
                    data = self._crawler.parse_chapter(link)
                    chapters_data.append(data)
                    success += 1
                    self._log(f"[OK] Ch.{data['chapter_number']}: {data['title'][:60]}")
                except Exception as e:
                    failed += 1
                    self._log(f"[FAIL] {link} — {e}")

                if idx < total_chaps:
                    self._crawler.random_delay()

            # Sort chapters ascending by number for epub
            chapters_data.sort(key=lambda x: int(x["chapter_number"]))

            # Build EPUB + TXT (with optional split)
            if chapters_data:
                self._log("=" * 50)
                safe_name = re.sub(r'[^\w\-]', '_', slug)

                # Split into parts if requested
                if split_every and split_every > 0:
                    parts = [chapters_data[i:i+split_every]
                             for i in range(0, len(chapters_data), split_every)]
                else:
                    parts = [chapters_data]

                total_parts = len(parts)
                epub_paths = []
                txt_paths  = []

                for part_idx, part_chaps in enumerate(parts, 1):
                    if total_parts > 1:
                        ch_start = part_chaps[0]["chapter_number"]
                        ch_end   = part_chaps[-1]["chapter_number"]
                        part_label = f"_phan{part_idx}_ch{ch_start}-{ch_end}"
                        part_title = f"{novel_title} — Phần {part_idx} (Ch.{ch_start}–{ch_end})"
                    else:
                        part_label = ""
                        part_title = novel_title

                    self._log(f"[BUILD] Phần {part_idx}/{total_parts}: {len(part_chaps)} chapters")
                    self._status_var.set(f"Building part {part_idx}/{total_parts}...")

                    epub_path = os.path.join(out_dir, f"{safe_name}{part_label}.epub")
                    build_epub(part_title, part_chaps, epub_path)
                    self._log(f"[DONE] EPUB: {epub_path}")
                    epub_paths.append(epub_path)

                    txt_path = os.path.join(out_dir, f"{safe_name}{part_label}.txt")
                    build_txt(part_title, part_chaps, txt_path)
                    self._log(f"[DONE] TXT:  {txt_path}")
                    txt_paths.append(txt_path)

                self._log(f"[STATS] Success: {success} | Failed: {failed} | Parts: {total_parts}")
                self.after(0, self._show_done, epub_paths, txt_paths, success, failed, total_parts)
            else:
                self._log("[ERROR] No chapters downloaded.")

        except Exception as e:
            self._log(f"[ERROR] {e}")
            import traceback
            self._log(traceback.format_exc())
        finally:
            if self._crawler:
                try:
                    self._crawler.stop()
                except:
                    pass
            self.after(0, self._finish)

    def _finish(self):
        self._running = False
        self._start_btn.configure(state="normal")
        self._stop_btn.configure(state="disabled")
        if self._status_var.get() not in ("Stopped", "Done!"):
            self._status_var.set("Finished")

    def _show_done(self, epub_paths, txt_paths, success, failed, total_parts=1):
        self._status_var.set("Done!")
        self._progress["value"] = 100

        if total_parts == 1:
            msg = (
                f"Saved successfully!\n\n"
                f"📖 EPUB: {epub_paths[0]}\n"
                f"📄 TXT:  {txt_paths[0]}\n\n"
                f"✅ Success: {success} chapters\n"
                f"❌ Failed:  {failed} chapters"
            )
        else:
            file_lines = "\n".join(
                f"  📖 {os.path.basename(e)}\n  📄 {os.path.basename(t)}"
                for e, t in zip(epub_paths, txt_paths)
            )
            msg = (
                f"Saved {total_parts} parts successfully!\n\n"
                f"{file_lines}\n\n"
                f"📁 Folder: {os.path.dirname(epub_paths[0])}\n"
                f"✅ Success: {success} chapters\n"
                f"❌ Failed:  {failed} chapters"
            )
        messagebox.showinfo("✅ Done!", msg)


# ─────────────────────────────────────────────
# MAIN
# ─────────────────────────────────────────────

if __name__ == "__main__":
    app = App()
    app.mainloop()
