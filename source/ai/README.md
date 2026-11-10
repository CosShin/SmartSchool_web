# Smart Classroom — AI Service

AI Service Python chạy riêng với webcam hoặc RTSP: **YOLO11n pretrained →
ByteTrack → people count**, cùng **InsightFace buffalo_l → embedding → cosine
matching → Known / Unknown**. Có Face Library, SQLite events, FastAPI và WebSocket
metadata. Không train hoặc fine-tune model.

Máy hiện tại đã có `.venv` Python 3.13, PyTorch CUDA và pretrained models. Xem
[VALIDATION.md](VALIDATION.md) để biết kết quả chạy thật và giới hạn kiểm thử.

## Video trên web SoftWare có sẵn

Chạy `./run_software_dashboard.ps1`, rồi mở
<http://localhost:3002/cameras/cam-a101-main>. Video WebRTC và tên/khung AI được
gắn vào đúng trang Camera A101 của `../SoftWare/apps/web-dashboard`.
Xem [hướng dẫn test](docs/software-dashboard.md) để đăng nhập và cấu hình.
Dừng bằng Ctrl+C hoặc `./stop_software_dashboard.ps1` trước khi chạy phiên khác.

## Chạy ngay trên máy hiện tại

Mở PowerShell tại thư mục dự án:

```powershell
# Mở cửa sổ camera nhận diện + HTTP API + WebSocket cùng lúc
.\run.ps1

# Chạy API không có cửa sổ, dùng cho production
.\run.ps1 -Headless

# Ép CPU
.\run.ps1 -Cpu
```

API docs: <http://localhost:8100/docs>. Backend chính có thể tiếp tục dùng cổng
8000. Cửa sổ và API dùng chung một camera/model runtime. `Q` hoặc đóng cửa sổ
sẽ dừng cả camera và API. Dừng lượt chạy hiện tại trước khi mở một test camera
riêng. `-DebugView` vẫn được hỗ trợ và tương đương chế độ mặc định có cửa sổ.

Lệnh Uvicorn trực tiếp sau đây chạy API headless:

```powershell
.\.venv\Scripts\python.exe -m uvicorn ai.main:app --host 0.0.0.0 --port 8100
```

`run.ps1` đọc `AI_HOST` / `AI_PORT` qua Settings và đặt tùy chọn RTSP trước khi
khởi động Python, cần thiết với một số bản OpenCV trên Windows. Launcher mặc định
bật cửa sổ 960×540 có thể resize, hiển thị trạng thái đang nạp model ngay khi mở.
`python -m ai.main --serve --debug` cũng mở camera và API cùng lúc.

## Kiến trúc

```text
Webcam / RTSP
    ↓
VideoStream: capture thread + reconnect 2 / 5 / 10 giây
    ↓
LatestFrameBuffer: một frame, frame mới ghi đè frame cũ
    ↓
CameraWorker: AI thread riêng theo room
    ├── YOLO11n: person only, tần suất tối đa YOLO_FPS
    │     └── ByteTrack → active IDs + timeout theo giây → people count
    └── InsightFace: detect + alignment + 512-d embedding
          └── L2 normalization → FaceDatabase → cosine matching
    ↓
EventManager: scene presence + cooldown + opt-in face crops
    ├── SQLite: persons / face_embeddings / face_events / ai_events
    └── ResultManager: một JSON mới nhất → FastAPI / WebSocket
```

Capture không chờ inference. AI chậm thì bỏ frame cũ, không tạo backlog. Mỗi
`CameraWorker` sở hữu cấu hình nguồn, room ID, thread, pipeline và tracker riêng.
Bản này phục vụ một room; có thể bổ sung registry nhiều worker và routing room
ở bản sau. Track ID chỉ là ID theo dõi, không phải định danh sinh trắc học.

People count dựa trên **unique active track IDs**, giữ track mất tạm thời trong
`TRACK_TIMEOUT_SECONDS`. Track đã bị ByteTrack loại vì trùng lặp được loại khỏi
counter ngay. Khi reconnect, trạng thái scene và tracking được reset. ID trong
process không bị reset khi khởi tạo room khác.

Detection có confidence từ `TRACK_LOW_CONFIDENCE` đến `PERSON_CONFIDENCE` chỉ
dùng cứu track đã có; track mới cần đạt `PERSON_CONFIDENCE`. Giữa các lần
inference, metadata giữ bbox lần cuối và cung cấp tuổi dữ liệu. Không đưa lại
cùng detection cũ vào tracker nhiều lần.

## Cài đặt mới — Python 3.11 trở lên

Đã kiểm thử với Python 3.13. Không dùng Python 3.8 mặc định trên máy này.

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
Copy-Item .env.example .env
```

Linux dùng `python3 -m venv .venv`, rồi `source .venv/bin/activate`.
Nếu không activate, thay `python` bằng đường dẫn Python trong `.venv`.

### CPU

```powershell
python -m pip install torch==2.9.1 torchvision==0.24.1 --index-url https://download.pytorch.org/whl/cpu
python -m pip install -r requirements.txt
```

### NVIDIA GPU

Ví dụ đã kiểm thử trên RTX 3050 Laptop với driver 592.82:

```powershell
python -m pip install -r requirements-gpu.txt
# Nếu cần test/lint, cài dev trước khi thay ONNX Runtime ở hai lệnh cuối
python -m pip install -r requirements-dev.txt
python -m pip uninstall -y onnxruntime
python -m pip install --force-reinstall --no-deps onnxruntime-gpu==1.23.2
python -c "import torch, onnxruntime as ort; print(torch.__version__, torch.cuda.is_available()); print(ort.get_available_providers())"
```

Hai wheel `onnxruntime` và `onnxruntime-gpu` cùng cung cấp module `onnxruntime`;
chỉ giữ một bản. InsightFace có thể kéo lại wheel CPU khi cài dependencies: sau
khi cài/upgrade requirements, lặp lại hai lệnh thay runtime nếu dùng GPU.

PyTorch CUDA 12.8 được pin cùng torchvision tương ứng. ONNX Runtime GPU 1.23.2
được kiểm thử cùng bộ này. Import torch trước khi tạo ONNX sessions để dùng DLL
CUDA/cuDNN đi kèm PyTorch. Tham khảo [PyTorch installation](https://pytorch.org/get-started/locally/)
và [ONNX Runtime CUDA provider](https://onnxruntime.ai/docs/execution-providers/CUDA-ExecutionProvider.html)
cho phần cứng khác. `DEVICE=auto` chọn CUDA khi có; lỗi CUDA lúc khởi tạo hoặc
inference sẽ thử CPU. Hai module có thể dùng device khác nhau sau fallback.

InsightFace **2.1** được dùng để tránh phụ thuộc build face3d/C++ của bản 0.7.3
trên Windows. Chỉ tải module detection và recognition, không phân tích tuổi/giới
tính. Model pack vẫn là `buffalo_l`. Pretrained weights giữ điều khoản riêng;
xem [InsightFace model zoo](https://github.com/deepinsight/insightface/blob/master/model_zoo/README.md)
và license Ultralytics khi sử dụng/phân phối.

Lần đầu cần internet tải `yolo11n.pt` và `buffalo_l`. Các lần sau dùng cache:

```text
ai/data/models/yolo11n.pt
ai/data/models/buffalo_l/
```

`YOLO_MODEL` có thể là đường dẫn `.pt` cục bộ. `FACE_MODEL_ROOT` là thư mục cha
của `models/`, mặc định bằng `DATA_DIR`. Không commit model, `.env`, ảnh hoặc DB.

## Cấu hình

Chỉnh `.env`, không cần sửa logic AI. Đường dẫn tương đối neo vào thư mục dự án.
Cấu hình cục bộ máy này dùng `PERSON_CONFIDENCE=0.70` sau lượt thử giảm nhận nhầm
vật nền; `.env.example` giữ điểm khởi đầu `0.40`. Cần calibration theo góc camera,
ánh sáng, kích thước người và mật độ lớp. Ngưỡng cao có thể bỏ sót người chỉ lộ
một phần hoặc ở xa.

| Biến | Mặc định | Ý nghĩa |
| --- | --- | --- |
| `ROOM_ID` | `room1` | Phòng đang chạy |
| `CAMERA_MODE` | `webcam` | `webcam` hoặc `rtsp` |
| `WEBCAM_ID` | `0` | Camera index |
| `WEBCAM_BACKEND` | `auto` | Windows thử DirectShow rồi MSMF nếu không mở được |
| `RTSP_URL` | trống | Bắt buộc khi dùng RTSP |
| `RTSP_TRANSPORT` | `tcp` | Tùy chọn FFmpeg theo process; dùng launcher trên Windows |
| `YOLO_FPS` | `10` | Tần suất inference tối đa |
| `FACE_RECOGNITION_FPS` | `3` | Tần suất face inference tối đa |
| `WEB_RESULT_FPS` | `5` | Tần suất WebSocket mỗi client |
| `TRACK_TIMEOUT_SECONDS` | `2` | Giữ track tạm mất detection |
| `FACE_MATCH_THRESHOLD` | `0.45` | Cosine threshold, cần calibration |
| `ENABLE_FACE_RECOGNITION` | `true` | Tắt model face và đăng ký ảnh nếu false |
| `SAVE_FACE_SNAPSHOTS` | `false` | Lưu crop khi event Known xảy ra |
| `SAVE_UNKNOWN_SNAPSHOTS` | `false` | Lưu crop khi event Unknown xảy ra |
| `FACE_EVENT_COOLDOWN` | `10` | Cooldown theo identity trong room |
| `UNKNOWN_EVENT_COOLDOWN` | `30` | Cooldown theo unknown track/session |
| `FACE_CACHE_SECONDS` | `1` | Hạn dùng nhãn face trong metadata |
| `FACE_CONFIRM_FRAMES` | `2` | Số lần đọc liên tiếp để xác nhận danh tính mới |
| `FACE_CONFIRM_THRESHOLD` | `0.50` | Ngưỡng bắt đầu; luôn ít nhất bằng FACE_MATCH_THRESHOLD |
| `FACE_KEEP_THRESHOLD` | `0.30` | Điểm gallery tối thiểu để kiểm tra tiếp với face anchor |
| `FACE_ANCHOR_THRESHOLD` | `0.60` | Điểm khớp với khuôn mặt đã xác nhận trên cùng track |
| `FACE_MATCH_MARGIN` | `0.06` | Chênh lệch tối thiểu với người gần thứ hai khi xác nhận |
| `FACE_IDENTITY_HOLD_SECONDS` | `2` | Giữ tên tạm khi tín hiệu suy yếu, không gia hạn bằng điểm yếu |
| `DATA_DIR` | `ai/data` | SQLite, Face Library, snapshots, models |
| `CORS_ORIGINS` | `[]` | Origin HTTP dashboard được phép, nếu gọi trực tiếp |

`ENABLE_ENTRY_EXIT_COUNTING=false` là điểm mở rộng cho virtual line counter.
Bản này chưa triển khai entry/exit; bật true trả lỗi cấu hình rõ ràng. Occupancy
không được dùng thay cho tổng số lượt vào/ra.

## Kiểm thử từng phase / webcam

```powershell
python test_camera.py --debug --duration 30 --report artifacts/phase1-camera.json
python test_yolo.py --debug --duration 30 --report artifacts/phase2-yolo.json
python -m ai.main --stage tracking --debug --duration 30 --report artifacts/phase3-tracking.json
python test_tracking.py --debug --duration 30 --report artifacts/phase4-counting.json
python test_face_detection.py --duration 30
python test_face_recognition.py
python -m ai.main --with-faces --debug --duration 30 --report artifacts/full-demo.json
```

Debug hiển thị bbox, Track ID, tên/similarity, FPS, people count và inference time.
Bbox vàng là track được giữ sau lần inference không quan sát được người. Đưa
người vào/ra khung hình, che khuất ngắn và chờ hơn timeout để kiểm tra count.
ByteTrack có thể đổi ID khi che khuất dài, người giao nhau hoặc detection sai;
kiểm thử ngắn không bảo đảm độ chính xác trong lớp đông người.

Lệnh `python -m ai.main` mặc định chạy baseline people detection/tracking/count;
thêm `--with-faces` để bật runtime nhận diện/events hoặc `--serve` để chạy API.
`--no-debug` chạy không có cửa sổ. Exit code CLI: `0` chạy được, `1` không có
camera frame/lỗi demo, `2` lỗi YOLO/tracker, `3` lỗi module face khi bật nhận diện.
Report chỉ lưu metadata, không chụp ảnh webcam.

## Đăng ký Face Library

### Đăng ký trực tiếp từ webcam

Trong cửa sổ mở bằng `run.ps1`, nhấn **R**, nhập tên và mã định danh rồi chọn
**Bắt đầu chụp 5 ảnh**. Đứng một mình, đưa mặt đủ gần, nhìn thẳng rồi xoay đầu
nhẹ trái/phải. Tiến trình xuất hiện trên video; **Esc** hủy trước khi lưu.
Sau khi hoàn tất, Face Library cập nhật ngay và camera hiển thị tên đã đăng ký.

Chức năng dùng chung buffer/model của service, không mở thêm webcam. Chỉ lưu
crop mặt từ các frame mới cách nhau, yêu cầu một mặt đủ lớn và embeddings nhất
quán. Timeout, nhiều mặt hoặc mất camera không làm thay đổi thư viện. Mã đã có
ảnh cần chủ động chọn **Thay thế ảnh đã đăng ký** để tránh ghi đè nhầm.

API tương đương (job chạy nền, nhận 202):

```powershell
Invoke-RestMethod -Method Post -Uri http://localhost:8100/api/faces/register-webcam `
  -ContentType 'application/json' `
  -Body '{"name":"Nguyen Van A","student_code":"SV001","samples":5}'
Invoke-RestMethod http://localhost:8100/api/faces/webcam/status
# Hủy lượt đang chụp
Invoke-RestMethod -Method Delete http://localhost:8100/api/faces/webcam
```

### Đăng ký từ ảnh có sẵn

Chuẩn bị **3–10 ảnh khác nhau**, mỗi ảnh đúng một khuôn mặt, đủ sáng và rõ.
Đăng ký cần ít nhất 3 ảnh hợp lệ. Ảnh lỗi được trả lý do: `invalid_image`,
`image_too_large`, `too_many_pixels`, `no_face`, `multiple_faces`...

CLI offline — dừng service khi dùng CLI chỉnh cùng Face Library:

```powershell
python register_face.py --name "Nguyen Van A" --student-id "SV001" --folder "./photos/nguyen_van_a"
```

API dùng multipart, không cần restart model:

```powershell
curl.exe -X POST http://localhost:8100/api/faces/register `
  -F "name=Nguyen Van A" -F "student_code=SV001" `
  -F "photos=@./photos/01.jpg" -F "photos=@./photos/02.jpg" -F "photos=@./photos/03.jpg"
```

```json
{
  "success": true,
  "person_id": 1,
  "name": "Nguyen Van A",
  "images_processed": 3,
  "valid_faces": 3,
  "rejected": []
}
```

Ảnh được re-encode JPEG, lưu trong `faces/SV001/<generation>/01.jpg...`.
SQLite lưu individual embeddings và normalized mean (`kind=sample/mean`,
float32 BLOB), không train classifier. Cosine matching xét cả sample và mean.
`EmbeddingStore` là abstraction để thay vector database sau này.

Đăng ký lại cùng `student_code` **thay thế** profile ảnh/embeddings, cập nhật tên.
Validation hoàn tất trước khi thay dữ liệu; ảnh không đủ hợp lệ không làm mất
profile cũ. Generation folder giúp đổi profile trong transaction. `student_code`
là khóa định danh không đổi qua PUT; PUT cập nhật tên.

Face Library luôn lưu ảnh upload chủ động. Các cờ `SAVE_*_SNAPSHOTS` chỉ điều
khiển ảnh từ recognition events, không áp dụng cho ảnh đăng ký.

## APIs

| Method | Endpoint | Chức năng |
| --- | --- | --- |
| GET | `/api/ai/status` | Camera, model status, device, performance |
| GET | `/api/ai/results` | Metadata mới nhất |
| GET / POST | `/api/persons` | Danh sách / tạo người chưa có embeddings |
| GET / PUT / DELETE | `/api/persons/{id}` | Chi tiết / đổi tên / xóa người và dữ liệu liên quan |
| POST | `/api/faces/register` | Đăng ký nhiều ảnh |
| POST | `/api/faces/register-webcam` | Bắt đầu lấy 3–10 mẫu từ webcam đang chạy |
| GET / DELETE | `/api/faces/webcam/status` / `/api/faces/webcam` | Tiến trình / hủy lượt chụp |
| DELETE | `/api/faces/{person_id}` | Xóa ảnh + embeddings, giữ person record |
| GET | `/api/events` | AI events và face events |
| DELETE | `/api/events` | Xóa history và snapshot liên quan |
| WebSocket | `/ws/ai` | JSON realtime, không chứa ảnh/video |

Lists nhận `limit` / `offset`; events có `room_id`. DELETE events có thể lọc
`room_id` / `person_id`; không có filter sẽ xóa toàn bộ history. Xóa person
cascade các face events / AI events có person ID và xóa ảnh, snapshot liên quan.
Cache identity được invalidated để không tiếp tục xuất tên đã xóa.

```powershell
curl.exe http://localhost:8100/api/ai/status
curl.exe http://localhost:8100/api/ai/results
curl.exe http://localhost:8100/api/persons
curl.exe "http://localhost:8100/api/events?limit=20&room_id=room1"
curl.exe -X PUT http://localhost:8100/api/persons/1 -H "Content-Type: application/json" -d '{"name":"Nguyen Van A Updated"}'
curl.exe -X DELETE http://localhost:8100/api/faces/1
curl.exe -X DELETE "http://localhost:8100/api/events?person_id=1"
curl.exe -X DELETE http://localhost:8100/api/persons/1
```

Demo API chưa có authentication. Triển khai qua backend/proxy có kiểm soát truy
cập nếu dùng ngoài máy cá nhân hoặc mạng demo tin cậy.

## Metadata và overlay

```json
{
  "room_id": "room1",
  "timestamp": 1793400000.2,
  "frame_timestamp": 1793400000.1,
  "frame_sequence": 100,
  "frame_size": {"width": 1280, "height": 720},
  "camera": {"online": true, "fps": 29.5, "session": 1},
  "ai": {"yolo": "running", "face_recognition": "running"},
  "people_count": 1,
  "recognized_count": 1,
  "unknown_count": 0,
  "unrecognized_count": 0,
  "people": [{
    "track_id": 12,
    "bbox": {"x": 0.2, "y": 0.1, "w": 0.2, "h": 0.7},
    "person_confidence": 0.93,
    "observed": true,
    "seconds_since_seen": 0.08,
    "face": {"detected": true, "status": "known", "name": "Nguyen Van A",
             "person_id": 1, "student_code": "SV001", "similarity": 0.82}
  }]
}
```

`person_id` là SQLite ID; `student_code` là mã SV riêng. Bbox normalized theo video
gốc, không mirror. `similarity` là cosine score, không phải xác suất đúng.
`unknown_count` chỉ đếm mặt đã phát hiện nhưng không match; người chưa thấy mặt
nằm trong `unrecognized_count`. Mặt không gắn được với body track được báo ở
`unassociated_faces_count`.

### Giữ nhận diện ổn định khi quay mặt nhẹ

Danh tính mới cần hai lần đọc mạnh liên tiếp và đủ khác người gần thứ hai.
Sau khi xác nhận, mỗi body track giữ một face embedding tham chiếu trong RAM.
Khi quay nhẹ làm điểm gallery giảm, tên vẫn được giữ nếu mặt hiện tại khớp mạnh
với tham chiếu đó và gallery vẫn gần đúng cùng người. Các lần đọc yếu không
được dùng cập nhật tham chiếu hoặc Face Library, tránh tự học nhầm dần.

Khi mất mặt/tín hiệu yếu, chỉ giữ tên tối đa 2 giây từ bằng chứng hợp lệ cuối.
Đổi sang mặt khác rõ rệt, người đã đăng ký khác, vị trí face nhảy xa, hết track,
camera reconnect hoặc thay/xóa thư viện sẽ xóa trạng thái tương ứng. Nhìn thẳng
camera để xác nhận trước, rồi thử quay nhẹ; che khuất lâu vẫn cần nhận diện lại.

Metadata thêm `identity_state` (`confirming`, `confirmed`, `tracking`, `held`),
`match_status` (kết quả gallery của lần đọc), `identity_similarity` (bằng chứng
đang hỗ trợ danh tính), `identity_expires_at`. `similarity` luôn giữ điểm gallery
thực tế, không sửa thành điểm cũ cao hơn. UI hiện “dang theo doi” hoặc “giu ten
tam”; tên vẫn hiện theo body track khi tạm mất face box. Event mới không được
phát chỉ vì đang giữ nhãn tạm. Không thu/lưu thêm ảnh khi bật cơ chế này.

`metadata_age_seconds`, `frame_timestamp`, `frame_sequence`, `camera.session`
giúp dashboard đánh giá độ mới và đồng bộ overlay. Track/nhãn face hết hạn được
loại khỏi API results ngay cả khi worker đang chờ inference. Inference chạy theo
sampled frames nên overlay không bảo đảm đồng bộ frame tuyệt đối với WebRTC.

Python client khi service đang chạy:

```powershell
python test_websocket.py --url ws://localhost:8100/ws/ai --messages 5
```

Ví dụ browser, với `video` là WebRTC video element và canvas cùng kích thước:

```javascript
const socket = new WebSocket("ws://localhost:8100/ws/ai");
socket.onmessage = ({ data }) => {
  const result = JSON.parse(data);
  const ctx = canvas.getContext("2d");
  ctx.clearRect(0, 0, canvas.width, canvas.height);
  if (!video.videoWidth || !video.videoHeight) return;
  const scale = Math.min(canvas.width / video.videoWidth, canvas.height / video.videoHeight);
  const width = video.videoWidth * scale, height = video.videoHeight * scale;
  const ox = (canvas.width - width) / 2, oy = (canvas.height - height) / 2;
  for (const person of result.people) {
    const b = person.bbox;
    ctx.strokeStyle = person.face.status === "known" ? "lime" : "orange";
    ctx.strokeRect(ox + b.x * width, oy + b.y * height, b.w * width, b.h * height);
    ctx.fillStyle = ctx.strokeStyle;
    ctx.fillText(`${person.face.name || "Person"} #${person.track_id}`,
                 ox + b.x * width, Math.max(15, oy + b.y * height - 5));
  }
};
```

Ví dụ trên giả định `object-fit: contain` và video không mirror. Slow WebSocket
client bị ngắt sau timeout send, không tích lũy queue kết quả.

## Events và quyền riêng tư

Các event: `PERSON_DETECTED`, `FACE_RECOGNIZED`, `UNKNOWN_FACE`,
`PEOPLE_COUNT_CHANGED`, `CAMERA_OFFLINE`, `CAMERA_ONLINE`, `AI_ERROR`.

Known cooldown theo person ID, Unknown theo track/session. Cooldown không bị
reset khi mặt luân phiên Known/Unknown hoặc tạm khuất nhưng body track còn ở
scene. Khi track đã rời scene sau timeout rồi quay lại, có thể phát event mới.
Snapshots chỉ là crop mặt, chỉ lưu khi flag tương ứng bật và có đúng source
frame của face bbox. DB lỗi không làm ghi ảnh mồ côi theo mỗi frame.

`ENABLE_FACE_RECOGNITION=false` giữ people detection/tracking và cho phép xóa dữ
liệu, không nạp model face. `SAVE_FACE_SNAPSHOTS=false` và
`SAVE_UNKNOWN_SNAPSHOTS=false` là mặc định. Xem các DELETE APIs để xóa ảnh,
embeddings, người và event history. Đường dẫn xóa được giới hạn trong Face
Library / snapshots; xóa person cũng dọn generation ảnh bị gián đoạn trước đó.

## RTSP và MediaMTX

```dotenv
CAMERA_MODE=rtsp
RTSP_URL=rtsp://192.168.4.1:8554/classroom1
RTSP_TRANSPORT=tcp
DEBUG_VIEW=false
```

Windows nên chạy `run.ps1`. Khi tự gọi Python trực tiếp, đặt biến này từ terminal
**trước khi khởi động Python** nếu cần buộc transport TCP:

```powershell
$env:OPENCV_FFMPEG_CAPTURE_OPTIONS='rtsp_transport;tcp'
python -m uvicorn ai.main:app --host 0.0.0.0 --port 8100
```

FFmpeg capture được truyền open/read timeout lúc mở stream. Retry mặc định
2 / 5 / 10 giây, không crash service. Một số driver webcam không hỗ trợ read
timeout; stop chờ hữu hạn và capture thread là daemon. Muốn cô lập tuyệt đối
driver native bị treo cần chuyển capture sang process riêng.

```text
Pi Camera → Raspberry Pi → MediaMTX ── RTSP → AI Service :8100
                                  └─ WebRTC → Browser video
AI Service ── WebSocket JSON → Browser canvas overlay
```

Video đi trực tiếp qua MediaMTX WebRTC; FastAPI cung cấp metadata, không encode
lại video cho overlay. Xem [MediaMTX documentation](https://mediamtx.org/docs/)
cho cấu hình Pi Camera, WebRTC và mạng/NAT.

Đã thử RTSP local với MediaMTX v1.21.3 và FFmpeg H.264 test pattern, gồm ngắt
publisher rồi reconnect. Để lặp lại trên Windows, cần FFmpeg trong PATH:

```powershell
.\scripts\get_mediamtx.ps1
$env:OPENCV_FFMPEG_CAPTURE_OPTIONS='rtsp_transport;tcp'
python -m scripts.smoke_rtsp
```

Script chỉ chạy MediaMTX local ở `127.0.0.1:18554`, tự dừng các tiến trình test;
không cài Windows service. Đây là test transport/inference, chưa thay nghiệm thu
Raspberry Pi/MediaMTX thực tế qua Wi-Fi hoặc 4G.

## Test tự động và end-to-end

```powershell
python -m pip install -r requirements-dev.txt
# Nếu dùng GPU, thay lại ONNX Runtime như hướng dẫn cài NVIDIA ở trên
python -m pytest
python -m ruff check .
python -m scripts.smoke_service
```

Test tự động không mở webcam hoặc tải model. Có ByteTrack thật với detection
sequence, CRUD/registration, malformed photos, cooldown/classification flapping,
fallback CUDA, failure isolation, snapshot cleanup, cache invalidation và
WebSocket. `smoke_service` dùng webcam + pretrained models + HTTP/WebSocket thật
cổng 8100, persistence cô lập trong `artifacts/`, đăng ký public sample rồi xóa.

`test_face_recognition.py` dùng ba biến thể độ sáng của cùng một crop từ ảnh mẫu
chính thức InsightFace. Test này xác minh cơ chế embedding/registration/matching,
không đo accuracy trên ảnh độc lập. Cần bổ sung ảnh đã được phép sử dụng của
người đăng ký và thử ở camera lớp học để calibration thực tế.

## Troubleshooting

- **Không mở webcam:** đóng Teams/Zoom/Camera, kiểm tra `WEBCAM_ID`, quyền camera
  cho desktop apps trong Windows, thử `WEBCAM_BACKEND=msmf` hoặc `dshow`.
- **Không thấy người / nhận nhầm nền:** chỉnh góc camera, ánh sáng và confidence;
  người chỉ lộ mặt hoặc quá nhỏ có thể không có body track. Không suy ra tên cho
  body khác nếu face không gắn được rõ ràng.
- **ID đổi / count tạm tăng:** ID switch và thời gian giữ track có thể tạo count
  tạm cao. Kiểm tra cảnh che khuất, FPS thực, threshold và camera ổn định.
- **FPS thấp:** thử `YOLO_IMAGE_SIZE=416`, `YOLO_FPS=5`,
  `FACE_RECOGNITION_FPS=1`, giảm resolution camera. Đây là rate limit, không bảo
  đảm model đạt tốc độ được cấu hình.
- **CUDA/provider lỗi:** kiểm tra đúng `.venv`, `nvidia-smi`, wheel PyTorch/ORT,
  chỉ giữ một ONNX Runtime. Log và status cho biết device thực của mỗi model.
- **Download lỗi:** kiểm tra DNS/proxy hoặc chuẩn bị model cache từ nguồn chính
  thức. Module AI lỗi vẫn để capture/API hoạt động và báo degraded.
- **RTSP 461 hoặc mất mạng:** đặt FFmpeg TCP từ process cha trên Windows, kiểm tra
  transport MediaMTX, source/publisher và camera URL. Không ghi credentials vào
  source control.
- **Database/storage lỗi:** inference tiếp tục; API lưu/xóa có thể trả 503. Kiểm
  tra log, quyền thư mục và dung lượng; restart sau khi sửa lỗi lưu trữ lúc boot.
- **TestClient treo trong sandbox Windows:** asyncio có thể bị chặn ở socketpair;
  chạy test từ terminal ngoài sandbox. Đây không phải lỗi API production.
- **GUI không có / tên Unicode:** dùng `--no-debug` ở môi trường headless.
  Font Hershey của OpenCV có giới hạn Unicode; JSON/dashboard vẫn nhận tên UTF-8.

Nguồn tham khảo: [Ultralytics tracking](https://docs.ultralytics.com/modes/track/),
[InsightFace](https://github.com/deepinsight/insightface),
[OpenCV environment options](https://docs.opencv.org/doc/doxygen/html/d6/dea/tutorial_env_reference.html),
[MediaMTX FFmpeg publishing](https://mediamtx.org/docs/publish/ffmpeg).
