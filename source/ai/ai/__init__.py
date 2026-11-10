"""Smart Classroom AI service, developed in verified phases."""

import os
from pathlib import Path

from dotenv import dotenv_values

# OpenCV's Windows DLL may cache its environment at import time. Set transport before
# any cv2 import; changing os.environ later is unreliable across Windows C runtimes.
_project = Path(__file__).resolve().parent.parent
_transport = (os.getenv("RTSP_TRANSPORT")
              or dotenv_values(_project / ".env").get("RTSP_TRANSPORT") or "tcp")
os.environ.setdefault("OPENCV_FFMPEG_CAPTURE_OPTIONS", f"rtsp_transport;{_transport}")

# Keep model-library caches in the project, including on restricted Windows accounts.
_cache = _project / ".cache"
for _variable, _folder in (("YOLO_CONFIG_DIR", "ultralytics"), ("MPLCONFIGDIR", "matplotlib")):
    _path = Path(os.environ.setdefault(_variable, str(_cache / _folder)))
    _path.mkdir(parents=True, exist_ok=True)
