# Chat Mockup Studio

App dựng khung chat (file `public/index.html`) kèm hệ thống **đăng ký → chờ duyệt → đăng nhập**
chạy trên Cloudflare Pages (`functions/_middleware.js`). Người chưa đăng nhập hoặc chưa được duyệt
không tải được app – việc chặn diễn ra trên máy chủ.

## Cấu trúc

| Đường dẫn | Nội dung |
|---|---|
| `public/index.html` | App (một file, chạy hoàn toàn trong trình duyệt) |
| `functions/_middleware.js` | Đăng ký, đăng nhập, trang duyệt nhân viên, chặn truy cập |

Trang có sẵn: `/register` (đăng ký) · `/login` (đăng nhập) · `/admin` (duyệt, chỉ quản trị viên) · `/logout` ·
`/avatar` (tải hộ một ảnh ngẫu nhiên từ Lorem Picsum cho nút 🎲, chỉ khi đã đăng nhập) ·
`/api/photos` (kho ảnh của tab 📤 Gửi ảnh, chỉ khi đã đăng nhập).

## Cài đặt lần đầu trên Cloudflare (khoảng 10 phút)

1. **Tạo nơi lưu tài khoản (KV):** Storage & databases → **KV** → Create → đặt tên `chat-studio-users`.
2. **Tạo project nối với GitHub:** Compute → Workers & Pages → Create → **Pages** →
   **Import an existing Git repository** → chọn repo `value-alpha-btc-bot` rồi điền:
   - Production branch: `chat-mockup-studio`
   - Framework preset: **None** · Build command: *(để trống)* · Build output directory: `public`
   - Root directory (trong *Advanced*): `chat-mockup`
   - Bấm **Save and Deploy**.
3. **Gắn KV:** project → Settings → **Bindings** → Add → *KV namespace* → Variable name **`USERS`** → chọn `chat-studio-users`.
4. **Tài khoản quản trị:** project → Settings → **Variables and secrets** → Add:
   - `ADMIN_EMAIL` (Text) = email của bạn
   - `ADMIN_PASSWORD` (**Secret**) = mật khẩu quản trị, ít nhất 10 ký tự
5. **Deploy lại để nhận cấu hình:** tab Deployments → bản mới nhất → **Retry deployment**.
6. Mở `https://<tên-project>.pages.dev` → đăng nhập bằng `ADMIN_EMAIL` / `ADMIN_PASSWORD` → vào trang **Duyệt nhân viên**.

> Không bật Cloudflare Access (Zero Trust) cho project này – nó sẽ chặn luôn trang đăng ký.

## Dùng hằng ngày

- Nhân viên mở link → **Đăng ký** (họ tên, email, mật khẩu) → thấy "Đang chờ duyệt".
- Bạn đăng nhập → `/admin` → **✅ Duyệt** / **❌ Từ chối**. Người đã duyệt có nút **⛔ Thu hồi**; **🗑 Xoá** để xoá hẳn.
- Thu hồi / xoá có hiệu lực ở lần tải trang kế tiếp của người đó (chậm tối đa khoảng 1 phút).
- Phiên đăng nhập kéo dài 7 ngày.

## Tab Chống copy (watermark)

Trong app, tab **🛡 Chống copy** gắn watermark chéo (tự nhập chữ, chỉnh độ đậm / cỡ / góc / khoảng cách / màu) và cho
thêm chữ ở vị trí bất kỳ lên ảnh. Ảnh đưa vào bằng "Lấy ảnh đang làm", chọn file, kéo-thả hoặc dán; xuất ra PNG đúng
kích thước gốc. Mọi xử lý diễn ra trong trình duyệt, ảnh chỉ lên máy chủ khi bấm **📤 Gửi ảnh**.

## Tab Gửi ảnh (kho ảnh chung)

Thành viên đã duyệt gửi ảnh vào kho chung ngay trong web: chọn file, kéo-thả, dán, hoặc bấm **📤 Gửi ảnh** ở bảng xuất ảnh /
menu chuột phải để gửi thẳng ảnh vừa tạo. Kho hiện theo từng ngày (giờ Việt Nam), kèm giờ và tên tài khoản người gửi.
Mọi thành viên đã duyệt đều xem, **Copy** và **Tải về** được tất cả ảnh. Ảnh gửi thẳng từ công cụ được gắn nhãn **Ảnh dựng**. Người gửi xoá được ảnh của mình, quản trị viên xoá được mọi ảnh.

Ảnh nằm trong KV `USERS` (khoá `photo:<id>`), không cần cấu hình thêm. Trình duyệt nén ảnh trước khi gửi (JPEG, tối đa 8 MP).
Mức trần đặt ở đầu phần "tab Gửi ảnh" của `functions/_middleware.js`: 800 MB tổng và 400 ảnh mỗi ngày, vì gói miễn phí của KV
chỉ có 1 GB và 1.000 lượt ghi mỗi ngày cho cả tài khoản Cloudflare, dùng chung với phần đăng nhập. Quản trị viên thấy dung
lượng đã dùng trong tab. Từ 700 MB tab hiện cảnh báo cho cả nhóm. Quản trị viên xoá được ảnh cũ theo từng tháng, tối đa 800 ảnh
mỗi ngày vì KV miễn phí chỉ cho 1.000 lượt xoá mỗi ngày và phần đăng nhập cũng cần. Cần nhiều chỗ hơn thì chuyển sang R2.

## Lưu dữ liệu trong trình duyệt

Mỗi cuộc chat lưu trong IndexedDB dưới khoá `chat:<id>`; ảnh lưu riêng một lần dưới khoá `img:<mã băm>` và dữ liệu
chat chỉ giữ tham chiếu `imgref:<mã>`. Nhờ vậy lịch sử hoàn tác (50 bước) và mỗi lần tự lưu không nhân bản ảnh.
Dữ liệu kiểu cũ (ảnh nằm thẳng trong chat) vẫn đọc được và tự chuyển sang kiểu mới ở lần lưu kế tiếp.
"Xuất JSON" / "Xuất sao lưu" luôn chứa ảnh đầy đủ.

## Cập nhật app

Mỗi lần có commit mới trên nhánh `chat-mockup-studio`, Cloudflare tự deploy lại. Danh sách tài khoản giữ nguyên.

## Bảo mật

- Mật khẩu được băm PBKDF2-SHA256 (100.000 vòng, salt riêng); không lưu mật khẩu gốc.
- Cookie phiên `HttpOnly; Secure; SameSite=Lax`; form từ trang khác bị từ chối.
- Giới hạn: 8 lần đăng nhập sai / 15 phút mỗi email; 5 lần đăng ký / giờ mỗi IP.

## Chạy thử trên máy

```bash
cd chat-mockup
npx wrangler pages dev public --kv USERS \
  --binding ADMIN_EMAIL=admin@example.com --binding ADMIN_PASSWORD=matkhau-thu-nghiem
```
