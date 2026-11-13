# Smart Classroom — THPT Trần Văn Ơn

<img src="source/dashboard/frontend/assets/tran-van-on-logo.png" alt="Logo Trường THPT Trần Văn Ơn" width="96">

Dashboard giám sát lớp học, cảm biến ESP32, camera Pi và AI nhận diện/liveness, phát hiện lửa–khói và tụ tập. Giao diện xanh dương, trắng và xanh ngọc theo nhận diện của trường.

![Ảnh minh họa giao diện tổng quan](docs/images/dashboard.jpg)

## Khách hàng: clone và chạy, không điền cấu hình

Trên Windows có Internet:

```powershell
git clone https://github.com/CosShin/SmartSchool_web.git
cd SmartSchool_web
.\START.cmd
```

Hoặc tải **Code → Download ZIP**, giải nén rồi bấm đúp **START.cmd**.

**START.cmd mở thẳng dashboard thật trên máy chủ trung tâm.** Khách chỉ đăng nhập tài khoản web đã được cấp; không nhập IP, MQTT, RTSP hay sửa file `.env`. Không cần cài Python, Node.js, Docker, AI hoặc Tailscale trên máy khách. Máy khách cũng không phải tải gói runtime 25/717 MB.

Địa chỉ máy chủ đã được điền sẵn trong `client-config.json`. Cảm biến, camera, WebSocket và phân tích AI được cung cấp từ cùng máy chủ đó. Thông tin kết nối thiết bị và mật khẩu chỉ nằm ở máy chủ.

**START_REAL.cmd** cũng mở cùng dashboard thật để khách đã dùng hướng dẫn cũ không gặp màn hình yêu cầu cấu hình nữa.

## Cập nhật trên máy khách

Mở PowerShell trong thư mục đã clone:

```powershell
git pull --ff-only origin main
.\START.cmd
```

Nếu trước đó đang chạy bản demo cục bộ của cùng bản sao, launcher sẽ dừng bản demo khi đã kết nối được máy chủ thật. Một máy chủ thật đang chạy trên cùng máy không bị dừng bởi thao tác mở dashboard.

## Khi máy chủ hoặc thiết bị offline

Máy chủ web/AI cần hoạt động để khách truy cập. Pi và ESP32 cần có nguồn và kết nối để gửi dữ liệu thật.

- Máy chủ không truy cập được: launcher báo rõ mất kết nối, **không tự chuyển sang demo**.
- Máy chủ đang để demo: launcher từ chối mở như một hệ thống thật.
- Pi/ESP32/camera offline: dashboard hiển thị trạng thái mất kết nối hoặc chưa có dữ liệu; không thay bằng số liệu mẫu.

Người quản lý cập nhật `client-config.json` trong repo nếu đổi địa chỉ máy chủ. Khách chỉ cần `git pull` rồi chạy lại, không tự điền thông số.

## Các nút chạy

| File | Người dùng | Tác dụng |
| --- | --- | --- |
| START.cmd | Khách hàng | Mở dashboard thật đã cấu hình sẵn |
| START_REAL.cmd | Khách hàng | Giống START.cmd; tương thích hướng dẫn cũ |
| START_DEMO.cmd | Người muốn xem thử offline | Chạy riêng dữ liệu mô phỏng trên máy này |
| SETUP_SERVER.cmd | Máy khách chuyển thành server | Nhập gói cấu hình riêng rồi cài/chạy web + AI trên máy đó |
| START_SERVER.cmd | Người triển khai máy chủ | Chạy web và AI cục bộ với thiết bị thật |
| STOP.cmd | Người chạy demo/máy chủ cục bộ | Dừng dịch vụ do bản sao này khởi chạy |
| CREATE_ACCOUNT.cmd | Người quản lý máy chủ riêng | Tạo/đặt lại tài khoản admin cục bộ |
| CHECK.cmd | Người quản lý máy chủ riêng | Kiểm tra thư viện AI CPU |
| REPAIR_AI.cmd | Người quản lý máy chủ riêng | Cài lại thư viện đã chốt; cần Internet |

Khách đóng tab trình duyệt để ngừng xem. STOP.cmd không tắt máy chủ trung tâm từ xa.

## Triển khai máy chủ riêng — chỉ dành cho người quản lý

**Muốn máy khách làm server cho bộ Pi + ESP32 hiện tại?** Nhận gói `server-setup.zip` riêng từ người quản lý, đặt cùng thư mục START.cmd rồi chạy `SETUP_SERVER.cmd`. Máy đó cần được cấp quyền truy cập Pi qua Tailscale. Các lần sau chạy `START_SERVER.cmd`; dashboard mở ở localhost trên máy mới, không phụ thuộc server cũ. Xem [hướng dẫn chuyển máy chủ](docs/TRANSFER_SERVER.md).

Máy chủ hiện có đã được cấu hình riêng. Phần dưới chỉ cần khi triển khai thêm một máy chủ mới, **khách xem dashboard không thực hiện các bước này**.

1. Sao chép `config/live.env.example` thành `config/live.env`; điền Pi và tài khoản MQTT.
2. Sao chép `config/ai.env.example` thành `config/ai.env`; điền RTSP camera Pi. Máy chủ phải truy cập được Pi qua LAN/Tailscale.
3. Bấm START_SERVER.cmd. Lần đầu tải bộ Python, AI CPU, model và FFmpeg khoảng 717 MB; tự đặt mật khẩu admin khi được hỏi.
4. Cấu hình HTTPS/Tailscale Funnel cho máy chủ, giữ đăng nhập web. Endpoint `/api/client-info` phải báo `application=smart-classroom`, `mode=live`, `auth_required=true`.
5. Cập nhật `client-config.json` với URL HTTPS công khai mới. Khách pull code là nhận được địa chỉ mới.

START_DEMO.cmd tự tải runtime web khoảng 25 MB ở lần đầu; dữ liệu camera/cảm biến/AI của chế độ này là mô phỏng. Demo không kết nối hoặc điều khiển board thật. Chỉ chạy demo khi chủ động chọn nút này.

## Mã nguồn và dữ liệu riêng

```text
client-config.json    URL máy chủ công khai, không chứa thông tin đăng nhập
bootstrap.ps1         Máy khách tự kết nối; trình cài demo/server khi được chọn
source/dashboard/    Backend FastAPI, frontend và kiểm thử web
source/ai/           YOLO, ByteTrack, InsightFace/liveness và cảnh báo camera
launcher.py          Quản lý các dịch vụ demo/server cục bộ
runtime-manifest.json URL và SHA-256 của runtime dành cho demo/server
config/*.env.example Mẫu cấu hình cho người triển khai máy chủ riêng
config/*.env         Cấu hình riêng, Git bỏ qua
runtime/, data/      Thư viện, database, khuôn mặt và log cục bộ, Git bỏ qua
```

Không đưa mật khẩu MQTT/camera, tài khoản web, token hoặc dữ liệu khuôn mặt lên GitHub. Khách không nhận các thông tin này khi clone; đăng nhập và phân quyền được xử lý trên máy chủ trung tâm.

## Các bản portable cũ

[Release v1.0.0](https://github.com/CosShin/SmartSchool_web/releases/tag/v1.0.0) giữ bộ portable trước khi có chế độ khách trung tâm. START.cmd trong ZIP portable cũ chạy demo cục bộ. Muốn luồng khách không cấu hình, hãy dùng bản source hiện tại trên nhánh main hoặc Download ZIP từ Code.

## Kiểm tra

Kiểm thử chế độ khách xác nhận: kết nối khi không có Python/runtime/.env; từ chối máy chủ demo, sai ứng dụng, không đăng nhập hoặc offline; không mở demo thay thế; không dừng máy chủ thật trên cùng PC. Endpoint nhận diện máy chủ chỉ công khai metadata, dữ liệu/camera/điều khiển vẫn yêu cầu đăng nhập.

Model và thư viện giữ giấy phép/điều khoản riêng; xem [THIRD_PARTY_NOTICES.txt](THIRD_PARTY_NOTICES.txt), licenses và các notice đi kèm runtime. Model InsightFace pretrained có điều khoản riêng cho nghiên cứu phi thương mại.
