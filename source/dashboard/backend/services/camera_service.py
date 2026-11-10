"""MediaMTX URLs only: no video/AI dependency is required in the mock phase."""
import os
from urllib.parse import urlsplit
from .. import config
from ..mqtt_client import bridge
from . import camera_relay


def camera_config(room_id):
    # The Pi fills webrtc_url with its current IP; the env value is only a fallback.
    webrtc_url = (bridge.cameras.get(room_id) or {}).get("webrtc_url") or os.getenv(room_id.upper()+"_WEBRTC_URL", "")
    if webrtc_url and not config.MOCK_MODE:
        # The Pi always reports its LAN IP; the browser on this PC must reach the Pi the way the backend does
        # (PI_HOST may be the LAN IP, minhan.local or the Tailscale IP).
        parts = urlsplit(webrtc_url)
        webrtc_url = parts._replace(netloc=config.MQTT_HOST + (":%d" % parts.port if parts.port else "")).geturl()
    return {"mock": config.MOCK_MODE,
            "webrtc_url": webrtc_url,
            "stream_url": f"/api/rooms/{room_id}/camera/stream" if not config.MOCK_MODE and camera_relay.available(room_id) else "",
            "rtsp_url_configured": bool(os.getenv(room_id.upper()+"_RTSP_URL")),
            "status": "mock" if config.MOCK_MODE else "configured" if webrtc_url else "not_configured"}
