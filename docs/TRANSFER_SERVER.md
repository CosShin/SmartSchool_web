# Chuyển web + AI sang máy Windows khác, giữ nguyên Pi và ESP32

ESP32 tiếp tục gửi MQTT về Pi. Máy mới chạy backend, AI, database và giao diện; lấy cảm biến/camera trực tiếp từ Pi. Sau khi chuyển giao thành công, máy chủ cũ có thể tắt. Không cần nạp lại ESP32 hoặc đổi MQTT broker trên Pi.

## Thực hiện trên máy nhận

1. Cài/đăng nhập Tailscale và được người quản lý cấp quyền truy cập Pi. Với tài khoản khách khác tailnet, người quản lý có thể [chia sẻ riêng thiết bị Pi qua lời mời Tailscale](https://tailscale.com/docs/features/sharing); khách chấp nhận lời mời bằng tài khoản của mình. Máy nhận phải kết nối được MQTT và camera trên Pi. Chỉ clone mã nguồn không tự cấp quyền mạng.
2. Clone repo hoặc cập nhật bằng `git pull --ff-only origin main`.
3. Nhận riêng file **server-setup.zip** từ người quản lý; đặt ngay cạnh SETUP_SERVER.cmd. File này chứa mật khẩu thiết bị, cần gửi qua kênh riêng và chỉ giao cho người vận hành server.
4. Bấm **SETUP_SERVER.cmd**. Chương trình kiểm tra gói rồi điền cấu hình Pi/MQTT/camera; lần đầu tự tải Python, AI CPU, model và FFmpeg khoảng 717 MB. Không cần cài Python thủ công.
5. Lần đầu tạo mật khẩu riêng cho tài khoản web `admin` khi được hỏi. Sau đó đăng nhập dashboard ở `http://127.0.0.1:8000` (hoặc cổng còn trống mà launcher thông báo).
6. Kiểm tra cảm biến cập nhật, camera chạy và AI nhận được hình ảnh. Pi/ESP32 phải đang bật; thiết bị offline sẽ không được thay bằng demo.

Các lần sau chỉ chạy:

```powershell
.\START_SERVER.cmd
```

Dừng dịch vụ trên máy này bằng STOP.cmd. START.cmd và START_REAL.cmd vẫn là nút **xem máy chủ trung tâm cũ**; chúng không bật server mới. START_DEMO.cmd là chế độ mô phỏng riêng.

Gói thiết lập chỉ chứa kết nối thiết bị và tham số AI. Máy nhận có database, khóa phiên và tài khoản web riêng; dữ liệu lịch sử và khuôn mặt đã đăng ký cần một lần chuyển dữ liệu riêng nếu muốn giữ lại. Liveness vẫn bật và giữ ngưỡng đã cấu hình. Bộ runtime mặc định dùng CPU, tốc độ tùy máy nhận.

## Người quản lý tạo gói cấu hình

Dùng Python đã có `python-dotenv` (runtime kèm repo hoặc môi trường web hiện tại):

```powershell
.\runtime\python\python.exe .\tools\export_server_setup.py --dashboard-env .\config\live.env --ai-env .\config\ai.env
```

Có thể chỉ định hai file `.env` của server đang chạy và đường dẫn đầu ra bằng `--output`. File mặc định được tạo tại `data/server-transfer/server-setup.zip`, bị Git bỏ qua. Exporter chỉ chọn cấu hình kết nối cần thiết; bỏ tài khoản, session secret, đường dẫn ổ đĩa máy gửi và đặt MQTT_CLIENT_ID rỗng để mỗi server có ID riêng. Importer không cần Python, kiểm tra tên file/checksum rồi sao lưu cấu hình cũ vào `data/setup-backups` trước khi thay.

Không đưa gói thiết lập hoặc hai file `.env` thật lên GitHub. Public repo chỉ chứa mã nguồn và mẫu cấu hình.

## Chuyển giao và truy cập từ xa

Giữ server cũ hoạt động cho tới khi đã kiểm tra server mới. Sau đó dừng web và AI trên server cũ để thống nhất nguồn phân tích/cảnh báo và nơi lưu dữ liệu. ESP32 và Pi tiếp tục chạy như cũ.

Dashboard local trên máy mới hoạt động độc lập với máy gửi. Muốn người khác truy cập Internet, cấu hình Tailscale Funnel trên **máy mới** bằng script `source/dashboard/start-public-test.ps1` khi web đang chạy cổng 8000 và đăng nhập đã bật. Giữ nguyên các dịch vụ khác trên Tailscale. Link công khai của máy mới khác link của máy cũ; chỉ cập nhật `client-config.json` trong repo sau khi có URL mới và đã kiểm tra xong.
