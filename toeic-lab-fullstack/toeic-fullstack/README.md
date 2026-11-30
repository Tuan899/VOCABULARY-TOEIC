# TOEIC LAB — Pink Full-stack

Giao diện hồng, 501 từ/cụm từ, 40 mục ngữ pháp, flashcard, trắc nghiệm, luyện viết, nhóm từ, lịch sử học. Backend FastAPI phục vụ cả giao diện và API từ cùng một địa chỉ. SQLite lưu tiến độ cho một tài khoản Admin dùng chung, phiên đăng nhập và mật khẩu PBKDF2-HMAC-SHA256 (600.000 vòng, salt ngẫu nhiên). Không lưu mật khẩu thô trong mã nguồn hoặc HTML.

## Chạy trên Windows (VS Code / PowerShell)

Mở thư mục giải nén, mở Terminal rồi chạy (Python 3.10+):

```powershell
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe app.py --setup
.\.venv\Scripts\python.exe app.py
```

Ở bước `--setup`, nhập mật khẩu bạn đã chọn (hai lần; khi gõ không hiện ký tự). Tên đăng nhập mặc định `Admin@123`. Không cần chạy lại setup mỗi lần mở web. Mở http://127.0.0.1:8000/ trong trình duyệt. Mật khẩu nên là mật khẩu mới, dài và khó đoán nếu đưa website lên Internet. Chạy lại `--setup` để đổi mật khẩu và vô hiệu hóa phiên cũ.

## Đưa lên Internet

GitHub dùng lưu mã nguồn; GitHub Pages không chạy Python/SQLite. Cần hosting hỗ trợ Python/ASGI và ổ đĩa bền vững (ví dụ VPS hoặc dịch vụ hosting Python). Tải các file trong thư mục này vào repo, không tải `.env`, thư mục `data` hay `.venv`.

- Build: `pip install -r requirements.txt`
- Start (shell Linux): `uvicorn app:app --host 0.0.0.0 --port ${PORT:-8000}`
- Biến môi trường bí mật `TOEIC_PASSWORD`: mật khẩu khởi tạo lần đầu (không commit lên GitHub). Sau khi tạo DB, mật khẩu lấy từ DB; thay biến môi trường không đổi mật khẩu hiện hữu.
- `TOEIC_USERNAME`: tùy chọn, mặc định `Admin@123`.
- `TOEIC_HTTPS=1`: bật cookie Secure khi hosting đã có HTTPS.
- `TOEIC_DB`: đường dẫn tới SQLite trên ổ đĩa bền vững, ví dụ `/data/toeic.sqlite3` nếu hosting đã gắn ổ đĩa tại `/data`. Nếu ổ đĩa tạm, dữ liệu có thể mất sau restart/deploy. Sao lưu DB định kỳ.
- Dùng một instance backend với SQLite. Nếu nhiều người đăng nhập cùng tài khoản, họ dùng chung tiến độ; các tab/thiết bị ghi đè snapshot gần nhất. Đây không phải hệ thống nhiều tài khoản. Không có tự động chuyển tiến độ LocalStorage từ bản GitHub Pages cũ.
- Link truy cập sẽ do hosting cung cấp sau khi triển khai. Không dùng link GitHub Pages cũ để chạy backend.

## API

| Method | Route | Chức năng |
|---|---|---|
| GET | / | Trang học được bảo vệ |
| GET | /login | Trang đăng nhập |
| POST | /api/login | Xác thực và cấp cookie phiên |
| POST | /api/logout | Hủy phiên |
| GET | /api/progress | Đọc tiến độ đã lưu |
| PUT | /api/progress | Lưu tiến độ |

API ghi yêu cầu header `X-TOEIC-Request: 1`; không bật CORS. Cookie HttpOnly, SameSite=Strict, phiên 24 giờ. Giới hạn 8 lần đăng nhập/5 phút/IP. Khi triển khai sau reverse proxy, cấu hình proxy tin cậy và giới hạn yêu cầu phù hợp. Kiểm tra HTTPS, sao lưu và bảo mật hosting trước khi sử dụng công khai. Dữ liệu học đã từng được công bố ở repo cũ không thể được thu hồi bằng cách thêm đăng nhập mới.
