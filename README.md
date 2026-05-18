# Novel Crawler — EPUB Exporter

Desktop app lấy nội dung truyện từ empirenovel.com và xuất ra file EPUB + TXT.

---

## Cách 1: Chạy bằng Python (dev)

```bash
pip install -r requirements.txt
python -m playwright install chromium
python novel_crawler_app.py
```

---

## Cách 2: Build thành file .exe

### Yêu cầu
- Python 3.9+ đã cài sẵn: https://www.python.org/downloads/
- Tất cả file phải cùng 1 thư mục:
  ```
  launcher.py
  novel_crawler_app.py
  build.py
  requirements.txt
  icon.ico   ← tùy chọn
  ```

### Build exe

```bash
python build.py
```

Kết quả:
```
dist/
  NovelCrawler.exe   (~50-80MB)
```

### Lần đầu chạy exe

App tự động:
1. Kiểm tra playwright, beautifulsoup4, lxml, ebooklib
2. Cài tự động nếu thiếu (cần internet)
3. Tải Playwright Chromium (~130MB) nếu chưa có
4. Mở app chính

Nếu cài thất bại → hiện link hướng dẫn:
- Python: https://www.python.org/downloads/
- Playwright: https://playwright.dev/python/docs/intro

---

## Lưu ý

Playwright Chromium KHÔNG bundle vào exe (quá lớn).
Được tải 1 lần và lưu tại:
- Windows: %LOCALAPPDATA%\ms-playwright\
- macOS: ~/Library/Caches/ms-playwright/
- Linux: ~/.cache/ms-playwright/
