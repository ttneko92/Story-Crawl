# Novel Crawler — EPUB Exporter

Desktop app lấy nội dung truyện từ empirenovel.com và xuất ra file EPUB.

---

## Cài đặt

```bash
# 1. Cài dependencies
pip install -r requirements.txt

# 2. Cài Playwright Chromium browser
python -m playwright install chromium

# 3. Chạy app
python novel_crawler_app.py
```

---

## Cách dùng

1. **SOURCE URL** — Nhập URL trang novel, ví dụ:
   ```
   https://www.empirenovel.com/novel/would-you-mind-if-i-play?page=1
   ```

2. **TOTAL PAGES** — Nhập `0` để tự động detect, hoặc nhập số cụ thể

3. **OUTPUT FOLDER** — Chọn thư mục lưu file EPUB

4. Nhấn **▶ START CRAWL**

---

## Xử lý Captcha

- Nếu gặp Cloudflare / captcha, app sẽ **tự động dừng và chờ**
- Solve captcha thủ công trên cửa sổ Chrome
- App tiếp tục tự động sau khi verify xong

---

## Lưu ý

- App sẽ thử kết nối Chrome debug mode (port 9222) trước
- Nếu không có Chrome, sẽ dùng Playwright Chromium headless
- File EPUB lưu tại output folder với tên slug của truyện
