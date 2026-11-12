# Smart Classroom — THPT Trần Văn Ơn

Dashboard giám sát **2 phòng học thông minh**, giao diện tiếng Việt, giao diện xanh dương/trắng theo logo Trường THPT Trần Văn Ơn. Bản đầu là demo local hoàn chỉnh, không cần ESP32, Raspberry Pi, broker hay camera thật.

Truy cập từ máy ở xa qua Tailscale, gồm camera Pi: xem [hướng dẫn Tailscale](docs/TAILSCALE_ACCESS.md).

## Chạy ngay trên Windows

Yêu cầu Python **3.8 trở lên**. Nên dùng Python 3.11+ khi triển khai mới. Không cần Node.js, Docker hoặc công cụ build frontend.

Mở PowerShell tại thư mục `smart-classroom`:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m uvicorn backend.main:app --reload
```

Mở **http://localhost:8000**. Swagger API: **http://localhost:8000/docs**.

Với môi trường ảo đã được thiết lập trong dự án này, chỉ cần dòng `uvicorn` ở trên. Có thể dùng `./start.ps1` để tự tạo môi trường nếu máy cho phép chạy script PowerShell. Dừng server bằng `Ctrl+C`.

Trên Linux/macOS:

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m uvicorn backend.main:app --reload
```

Bootstrap 5, Chart.js 4 và Lucide đã được lưu tại `frontend/vendor/`. Sau khi cài Python dependencies, demo chạy không cần Internet và không tải tài nguyên từ CDN.

## Những gì đã hoạt động

- **Dashboard:** 4 KPI chính, trạng thái 4G/MQTT/Pi/AI/camera, 2 phòng học, preview sơ đồ, camera mô phỏng, cảnh báo và biểu đồ nhiệt độ cập nhật trực tiếp.
- **Danh sách phòng:** chọn phòng trước khi vào chi tiết; thông tin cảm biến, số người, camera và khói.
- **Chi tiết phòng:** 5 tab Sơ đồ / Thiết bị / Biểu đồ / Camera / Lịch sử. SVG 2D gồm bảng, bàn, ghế, cửa, cửa sổ và 9 marker thiết bị.
- **Sơ đồ tương tác:** nhấn marker để mở panel bên phải. Đèn 1, đèn 2 dùng switch độc lập; chờ ACK mô phỏng 500 ms, hiển thị `Sending...` rồi `Success` hoặc lỗi.
- **Loa:** hộp thoại xác nhận, trạng thái đang phát và hoàn tất sau khoảng 1 giây. Demo mô phỏng trạng thái, không phát âm thanh thật.
- **Camera & AI:** cảnh lớp học minh họa bằng SVG, nhãn mô phỏng, AI overlay, đổi phòng, chọn độ phân giải, fullscreen và tải ảnh PNG. Số người, đã nhận diện, chưa xác định, FPS và danh sách tên giả lập.
- **Lịch sử:** lọc phòng, cảm biến, khoảng 1 giờ / trong ngày / 7 ngày / 30 ngày, ngày kết thúc; thống kê min/max/avg, 5 loại Chart.js, phân trang, xuất CSV theo bộ lọc.
- **Cảnh báo:** lọc phòng/loại/trạng thái, phân trang, xác nhận xử lý, lưu thời gian xử lý vào SQLite. Hỗ trợ nhãn smoke, noise, temperature, low light, ESP32/camera/4G/MQTT/AI offline.
- **Cài đặt:** ngưỡng nhiệt độ/ồn/ánh sáng/khói kèm toggle; tên phòng/lớp, sức chứa; chất lượng và overlay camera. Lưu trên backend, giữ lại sau khi tải lại trang/khởi động lại server.
- **Realtime:** WebSocket mỗi 2 giây, tự kết nối lại theo backoff. Banner mất kết nối, vô hiệu hóa điều khiển khi offline; loading, empty, error và retry states.
- **Responsive:** desktop 1366×768 trở lên, tablet, mobile; sidebar thu gọn trên desktop và menu dạng drawer trên màn hình nhỏ. Điều hướng dùng hash, không reload toàn trang.

## Dữ liệu mô phỏng

`MOCK_MODE=true` mặc định trong `backend/config.py`. Backend là nguồn dữ liệu duy nhất; các giá trị thay đổi mỗi 2 giây, không được viết cứng trong HTML. `frontend/js/mock-data.js` chứa metadata cảm biến, marker và dữ liệu dựng cảnh camera.

Lần chạy đầu tự tạo `database/smart_school.db`, 30 ngày lịch sử mẫu và một số cảnh báo mẫu. Phòng 2 có độ ồn cao hơn ngưỡng để minh họa cảnh báo. Cùng một loại cảnh báo trong một phòng được giới hạn tạo mới trong 5 phút; xử lý một sự kiện không đồng nghĩa giá trị cảm biến đã trở về bình thường.

Múi giờ hiển thị/lọc ngày: **Asia/Ho_Chi_Minh (UTC+7)**. Database lưu timestamp UTC ISO 8601.

SQLite có các bảng `rooms`, `sensor_data`, `alerts`, `devices`, `ai_events`, `face_events` và `settings`. Không cần migration thủ công cho bản đầu. Nếu muốn tạo lại demo, dừng server, sao lưu rồi đổi tên tệp database; server sẽ tạo database mới ở lần khởi động kế tiếp.

## Cấu trúc

```text
smart-classroom/
├── frontend/
│   ├── index.html, rooms.html, camera.html, history.html, alerts.html, settings.html
│   ├── assets/favicon.svg
│   ├── css/style.css
│   ├── vendor/                 # Bootstrap / Chart.js / Lucide lưu local
│   └── js/
│       ├── app.js, layout.js   # Layout, router, command feedback
│       ├── config.js, ui.js     # Store, config, thành phần dùng chung
│       ├── dashboard.js, rooms.js, camera.js
│       ├── history.js, alerts.js, settings.js
│       └── charts.js, websocket.js, mock-data.js
├── backend/
│   ├── main.py, config.py, models.py
│   ├── database.py, mqtt_client.py, websocket_manager.py
│   └── services/
│       └── room_service.py, alert_service.py, camera_service.py, ai_service.py
├── database/smart_school.db    # Tự sinh khi khởi động
├── tests/                     # API integration + Chrome end-to-end
├── requirements.txt, requirements-dev.txt
├── .env.example, start.ps1
└── README.md
```

Các tệp `.html` phụ là entry point tương thích đường dẫn trực tiếp, dùng chung router và modules. Room UI được render từ cùng một cấu trúc dữ liệu, không nhân bản logic giữa hai phòng.

## API

| Method | Endpoint | Chức năng |
|---|---|---|
| GET | `/api/rooms` | Danh sách phòng và trạng thái hiện tại |
| GET | `/api/rooms/{room_id}` | Chi tiết phòng |
| GET | `/api/rooms/{room_id}/history` | Dữ liệu, thống kê, chart, phân trang/CSV |
| POST | `/api/rooms/{room_id}/mode` | `{"mode":"auto"}` hoặc `{"mode":"manual"}`; trả `confirmed` chỉ khi ESP32 xác nhận |
| POST | `/api/rooms/{room_id}/relays` | `{"relay1": true}` và/hoặc `{"relay2": false}`; HTTP 409 khi phòng đang AUTO (`/control` là tên cũ) |
| GET | `/api/rooms/{room_id}/events` | Nhật ký đổi chế độ, đèn, kết quả lệnh, online/offline |
| GET | `/api/gateway/status` | Trạng thái Pi gateway gần nhất và độ mới |
| POST | `/api/auth/login`, `/api/auth/logout`; GET `/api/auth/me` | Đăng nhập bằng cookie phiên |
| POST | `/api/rooms/{room_id}/speaker` | `{"speaker":"warning"}` hoặc `{"speaker":"beep"}` |
| GET | `/api/rooms/{room_id}/camera` | Cấu hình WebRTC, không trả RTSP URL |
| GET | `/api/rooms/{room_id}/faces` | Nhận diện gần nhất |
| GET | `/api/alerts` | Cảnh báo gần đây, tối đa 1.000 |
| POST | `/api/alerts/{id}/resolve` | Xác nhận xử lý |
| GET / PUT | `/api/settings` | Đọc/lưu cấu hình đã validate |
| GET | `/api/system/status` | Trạng thái dịch vụ và mock mode |
| WS | `/ws/realtime` | Snapshot rooms, alerts, system |

`room_id`: `room1` hoặc `room2`.

Ví dụ lịch sử:

```text
/api/rooms/room1/history?range=7d&date=2026-10-31&sensor=noise&page=1&limit=10
/api/rooms/room1/history?range=7d&sensor=noise&export=true
```

`sensor=all` trả/xuất tất cả 5 cảm biến; sensor cụ thể lọc biểu đồ/thống kê hiển thị và cột CSV. Bảng Recent Records vẫn cho phép đối chiếu mọi cảm biến. Chart payload được giới hạn 120 điểm; thống kê và CSV dùng toàn bộ bản ghi trong khoảng lọc.

## Kết nối thiết bị thật (Raspberry Pi gateway + ESP32)

Sao chép `.env.example` thành `.env`, điền `PI_HOST` và `MQTT_PASSWORD`, đặt `MOCK_MODE=false`, rồi chạy `.\start.ps1`
(tương đương `uvicorn backend.main:app --reload --env-file .env`). Hợp đồng chuẩn nằm ở `~/smart-classroom-pi/README.md`
trên Pi; phần dưới tóm tắt cách backend dùng nó.

```text
ESP32 → school/<room>/telemetry, /state, /status, /status/detail, /ack ─┐
Pi    → school/gateway/status, school/camera/room1/status ─────────────┤→ Mosquitto (Pi) → FastAPI → WebSocket → UI
UI → FastAPI → school/<room>/control (QoS 1, retain=false) → ESP32 → relay / loa / chế độ
Browser ← WebRTC trực tiếp từ Pi; AI service ← RTSP trực tiếp từ Pi
```

### AUTO / MANUAL

ESP32 là bộ điều khiển đèn duy nhất. Backend không chạy logic AUTO và không tự đổi trạng thái thật khi chưa có xác nhận.

- **Trạng thái chính thức** đến từ `school/<room>/state` (retained): `mode`, `relay1`, `relay2`, `last_control_source`
  và các trường AUTO nếu firmware gửi (`automation_status`, `light_lux`, `lux_simulated`, …). Telemetry cũng cập nhật
  relay. Thay đổi do nút vật lý hoặc AUTO được đẩy qua WebSocket ngay (không chờ chu kỳ 2 giây) và ghi vào nhật ký.
- **Lệnh** (`/mode`, `/relays`, `/speaker`): một `command_id` mới, gửi đúng một lần. Kết quả `confirmed` khi có ACK
  `success:true` của đúng phòng đó *và* trạng thái ESP32 báo về khớp yêu cầu, trong `COMMAND_TIMEOUT_SECONDS`
  (mặc định 5 giây). Không ACK: HTTP 504. ACK nhưng chưa thấy trạng thái mới: HTTP 504. ESP32 từ chối: HTTP 502 kèm lý
  do. Mất MQTT: HTTP 503. Không bao giờ tự gửi lại; lệnh còn treo trong paho bị xóa khi kết nối lại để không chạy muộn.
- **AUTO khóa đèn:** đang AUTO thì `/relays` trả 409 và giao diện khóa công tắc. Người dùng phải tự chuyển MANUAL.
- **Offline:** phòng offline hoặc Pi im lặng thì không gửi lệnh (503), giao diện hiện "—" thay cho BẬT/TẮT cũ.

### Tài khoản và phân quyền

Khi `MOCK_MODE=false`, mọi API và WebSocket cần đăng nhập (`AUTH_ENABLED`). Tài khoản nằm trong `users.json`
(gitignore, mật khẩu PBKDF2); tạo bằng lệnh sau, mật khẩu được hỏi trong terminal:

```powershell
.\.venv\Scripts\python.exe -m backend.auth add admin admin
.\.venv\Scripts\python.exe -m backend.auth add gv-a1 controller room1
.\.venv\Scripts\python.exe -m backend.auth add xem viewer
```

Admin: đổi chế độ, đèn, cấu hình. Controller: chỉ các phòng được giao. Viewer: chỉ xem. Đặt `SESSION_SECRET` dài và ngẫu
nhiên trong `.env` để phiên đăng nhập không mất khi khởi động lại. Chỉ dùng trong mạng nội bộ, chưa có HTTPS.

### Lịch sử

`sensor_data` ghi tối đa một dòng mỗi `HISTORY_INTERVAL_SECONDS` (10 giây) mỗi phòng và xóa sau `HISTORY_RETENTION_DAYS`
(30 ngày). Bảng `events` lưu đổi chế độ, đổi đèn (kèm nguồn: Dashboard, AUTO, nút vật lý), kết quả từng lệnh và
online/offline, xóa sau `EVENT_RETENTION_DAYS` (90 ngày). Không lưu mật khẩu MQTT.

- **Online:** phòng và camera lấy từ `rooms.<room>.online` trong `school/gateway/status`. Pi im lặng quá 15 giây hoặc báo
  `online:false` thì phòng/camera coi như không xác định. `last_seen_seconds:null` hiển thị "Chưa có thiết bị".
- **Telemetry (firmware 0.3.0-app):** `temperature`, `humidity`, `light`, `noise_db_relative` (dBFS tương đối, không phải
  dB SPL) và `mq2_raw` (ADC thô 0–4095, không phải ppm; bỏ qua khi `mq2_warming_up`). Giá trị `null` là cảm biến lỗi và
  hiển thị "—". Ngưỡng mặc định −20 dBFS và 1500 ADC chưa hiệu chuẩn; chỉnh trong Cài đặt.
- **Điều khiển:** xem mục AUTO / MANUAL ở trên. Payload chỉ gồm `command_id` và `mode`, `relay1`, `relay2` hoặc `speaker`
  (`beep`/`warning`).
- **Camera / AI:** URL WebRTC lấy từ camera status, thay host bằng `PI_HOST` (đúng cả khi dùng Tailscale). Số người và
  nhận diện lấy từ AI service (`AI_SERVICE_URL`, dự án AL Sever) đọc RTSP của Pi; khung AI qua `/ws/ai` không chứa video.
- **Không** chạy simulator publish vào `school/...` khi nối Pi thật: dữ liệu giả ghi đè status retained của board.

Chỉ dùng trong mạng nội bộ: chưa có HTTPS và broker chưa có TLS. Database demo không tự bị xóa khi đổi mode; nên dùng
`DATABASE_PATH` riêng cho dữ liệu thiết bị thật.

## Kiểm thử

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m pytest tests/test_api.py -q
```

Bộ test API sử dụng SQLite tạm, không sửa database demo.

Sau khi chạy server, kiểm thử UI với Google Chrome sẵn trên máy:

```powershell
.\.venv\Scripts\python.exe tests/browser_check.py
```

Chạy navigation, marker, ACK đèn, xác nhận loa, camera/overlay/chụp ảnh, chart, history/filter/pagination/CSV, resolve alert, save/reload settings, responsive 1440/1366/1024/768/390 px và reconnect. Ảnh kiểm chứng lưu tại `test-results/`. Bộ kiểm thử UI có tương tác trên dữ liệu demo: bật/tắt đèn và xử lý cảnh báo; dùng môi trường demo khi chạy.

## Thư viện frontend

- Bootstrap 5.3.3 — MIT
- Chart.js 4.4.8 — MIT
- Lucide 0.468.0 — ISC

Các thư viện được giữ nguyên bản phát hành; thông tin license đầy đủ trong `frontend/vendor/LICENSES.txt`.

## Thiết kế giao diện

Bản giao diện mới áp dụng skill `frontend-design`, giữ logo TTL gốc và theme xanh lá/trắng. Font Be Vietnam Pro được lưu local trong `frontend/assets/fonts/` theo giấy phép OFL. Dashboard ưu tiên sơ đồ hai phòng học, cảnh báo có hành động và biểu đồ nhiệt độ có thể chuyển phòng. Chi tiết nhận xét và quyết định thiết kế: [DESIGN.md](DESIGN.md).
