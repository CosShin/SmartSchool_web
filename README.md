# Smart Classroom — THPT Trần Văn Ơn

<img src="source/dashboard/frontend/assets/tran-van-on-logo.png" alt="Logo Trường THPT Trần Văn Ơn" width="96">

Dashboard tiếng Việt giám sát lớp học, cảm biến ESP32, camera Pi và AI nhận diện/liveness, phát hiện lửa–khói và tụ tập. Giao diện xanh dương, trắng và xanh ngọc theo nhận diện của trường.

![Giao diện tổng quan với logo và màu của trường](docs/images/dashboard.jpg)

## Clone và chạy ngay trên Windows

Yêu cầu **Windows 10/11 64-bit**, có Internet ở lần chạy đầu. Không cần cài Python, Node.js, Docker hoặc CUDA.

```powershell
git clone https://github.com/CosShin/SmartSchool_web.git
cd SmartSchool_web
.\START.cmd
```

Hoặc tải **Code → Download ZIP**, giải nén toàn bộ rồi bấm đúp **START.cmd**.

Lần đầu, chương trình tự tải bộ Python và thư viện web khoảng **25 MB** từ Releases, kiểm tra SHA-256 rồi mở trình duyệt. Các lần sau chạy bằng bộ đã tải. Nếu cổng 8000 đang bận, chương trình chọn một cổng trống trong 8000–8019.

**START.cmd chạy DEMO**: dữ liệu cảm biến, camera và AI là mô phỏng; không cần Pi/ESP32 và không gửi lệnh tới thiết bị thật. Bấm **STOP.cmd** để dừng dịch vụ của bản sao này.

## AI và thiết bị thật

1. Chạy START.cmd một lần để tạo hai file cấu hình riêng trong `config`.
2. Điền địa chỉ Pi, username/password MQTT trong `config/live.env`.
3. Điền RTSP_URL camera Pi trong `config/ai.env`. Máy nhận cần truy cập được Pi qua LAN hoặc Tailscale. Để thử bằng webcam máy nhận, đổi CAMERA_MODE=webcam và WEBCAM_ID=0.
4. Bấm **START_REAL.cmd**. Lần đầu chương trình tự tải bộ AI CPU đầy đủ, model và FFmpeg, khoảng **717 MB**. Sau khi tải xong, đặt mật khẩu cho tài khoản admin mới khi được hỏi.

Chế độ thật chạy cả dashboard và AI. Không cần GPU NVIDIA; FPS phụ thuộc CPU và độ phân giải camera. Cảm biến chỉ cập nhật khi Pi và ESP32 online. Cấu hình Pi/Tailscale, tài khoản, khuôn mặt và lịch sử của người phát triển không được gửi kèm.

Đăng ký khuôn mặt mới qua nút **Thêm khuôn mặt**; kiểm tra liveness vẫn bắt buộc. Webcam có thể dùng để thử AI; xem video Pi trên dashboard cần nguồn RTSP/WebRTC đã cấu hình.

| File | Tác dụng |
| --- | --- |
| START.cmd | Mở demo |
| START_REAL.cmd | Mở web và AI với thiết bị/camera thật |
| STOP.cmd | Dừng dịch vụ do bản sao này khởi chạy |
| CREATE_ACCOUNT.cmd | Tạo/đặt lại tài khoản admin cục bộ |
| CHECK.cmd | Tải nếu cần và kiểm tra bộ thư viện AI CPU |
| REPAIR_AI.cmd | Cài lại thư viện theo phiên bản đã chốt; cần Internet |

Nếu đổi giữa demo và thật, launcher tự dừng dịch vụ cũ của cùng bản sao. Không dừng ứng dụng hay dashboard ở thư mục khác.

## Bản portable dùng offline

Tải **[SmartClassroom-Windows-20261110.zip](https://github.com/CosShin/SmartSchool_web/releases/download/v1.0.0/SmartClassroom-Windows-20261110.zip)** tại [Releases](https://github.com/CosShin/SmartSchool_web/releases/latest). Gói này đã có Python, web, AI CPU, model và FFmpeg; giải nén rồi mở START.cmd. Có file SHA-256 kèm theo để kiểm tra khi chuyển máy.

## Mã nguồn và dữ liệu

```text
source/dashboard/     FastAPI, frontend, kiểm thử web
source/ai/            YOLO, ByteTrack, InsightFace, liveness, cảnh báo camera
launcher.py           Khởi chạy/dừng dịch vụ, đường dẫn theo thư mục hiện tại
bootstrap.ps1         Tải và xác minh runtime từ Releases
runtime-manifest.json Phiên bản, URL, SHA-256 của runtime
config/*.env.example  Mẫu cấu hình công khai
config/*.env          Cấu hình của máy nhận, Git bỏ qua
runtime/              Python/thư viện đã tải, Git bỏ qua
data/                 Database, tài khoản, model và log cục bộ, Git bỏ qua
```

Web và API AI mặc định chỉ nghe trên 127.0.0.1. Chương trình không tự mở truy cập công khai. Muốn cho người ở xa xem, cần cấu hình riêng Tailscale/Funnel trên máy nhận và giữ yêu cầu đăng nhập.

Khi cập nhật code: STOP.cmd → git pull → START.cmd hoặc START_REAL.cmd. Không đưa config/*.env, data, runtime, cơ sở dữ liệu hay ảnh khuôn mặt vào commit.

## Kiểm tra đã thực hiện

Bản CPU được thử từ một bản sao ở thư mục khác trên Windows: web demo, dữ liệu cập nhật, WebSocket, YOLO, InsightFace/liveness và fire–smoke. Kho khuôn mặt khởi tạo trống. Không mở camera hay gửi lệnh tới phần cứng trong các kiểm tra gói.

Các model và thư viện giữ giấy phép/điều khoản riêng; xem [THIRD_PARTY_NOTICES.txt](THIRD_PARTY_NOTICES.txt), thư mục licenses và các notice đi kèm runtime. Model InsightFace pretrained có điều khoản riêng cho nghiên cứu phi thương mại.
