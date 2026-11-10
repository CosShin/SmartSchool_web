"""On-demand HTTPS camera preview for viewers outside the Pi's private network.

One FFmpeg reader per room supplies all viewers. Nothing is recorded on disk.
RTSP credentials remain on the server and FFmpeg stderr is never returned to clients.
"""
import asyncio
import os
import shutil
import subprocess
import threading
import time

from fastapi import HTTPException

MAX_VIEWERS = 5
FRAME_TTL = 5


def source(room_id):
    return os.getenv(room_id.upper() + "_RTSP_URL", "")


def executable():
    return shutil.which(os.getenv("FFMPEG_PATH", "ffmpeg"))


def available(room_id):
    return bool(source(room_id) and executable())


def jpeg_frames(pipe):
    """Split image2pipe output without retaining an unbounded malformed frame."""
    pending = b""
    while chunk := pipe.read(4096):
        pending += chunk
        while True:
            start = pending.find(b"\xff\xd8")
            if start < 0:
                pending = pending[-1:]
                break
            end = pending.find(b"\xff\xd9", start + 2)
            if end < 0:
                pending = pending[start:]
                break
            yield pending[start:end + 2]
            pending = pending[end + 2:]
        if len(pending) > 2_000_000:
            raise ValueError("Camera frame exceeds preview limit")


class Relay:
    def __init__(self, room_id):
        self.room_id = room_id
        self.lock = threading.Lock()
        self.viewers = 0
        self.frame = None
        self.sequence = 0
        self.captured = 0
        self.process = None
        self.thread = None
        self.stopped = threading.Event()

    def acquire(self):
        with self.lock:
            if self.viewers >= MAX_VIEWERS:
                raise HTTPException(429, "Camera đang có nhiều người xem. Vui lòng thử lại sau.")
            self.viewers += 1
            if not self.thread or not self.thread.is_alive():
                self.stopped.clear()
                self.thread = threading.Thread(target=self.run, daemon=True)
                self.thread.start()

    def release(self):
        with self.lock:
            self.viewers = max(0, self.viewers - 1)

    def latest(self):
        with self.lock:
            if time.monotonic() - self.captured > FRAME_TTL:
                return self.sequence, None
            return self.sequence, self.frame

    def stop(self):
        self.stopped.set()
        with self.lock:
            process = self.process
        if process and process.poll() is None:
            process.terminate()
        if self.thread:
            self.thread.join(timeout=3)

    def run(self):
        try:
            while not self.stopped.is_set():
                with self.lock:
                    if not self.viewers:
                        # Clear the reference under the same lock used by acquire().
                        self.thread = None
                        return
                args = [executable(), "-hide_banner", "-loglevel", "error", "-nostdin",
                        "-rtsp_transport", "tcp", "-timeout", "5000000", "-i", source(self.room_id),
                        "-an", "-vf", "fps=5,scale=960:-2", "-threads", "1", "-q:v", "6",
                        "-f", "image2pipe", "-vcodec", "mjpeg", "pipe:1"]
                process = None
                try:
                    process = subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                               creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                    with self.lock:
                        self.process = process
                    for frame in jpeg_frames(process.stdout):
                        with self.lock:
                            self.frame, self.captured = frame, time.monotonic()
                            self.sequence += 1
                            done = not self.viewers or self.stopped.is_set()
                        if done:
                            break
                except (OSError, ValueError):
                    pass
                finally:
                    if process:
                        if process.poll() is None:
                            process.terminate()
                        try:
                            process.wait(timeout=2)
                        except subprocess.TimeoutExpired:
                            process.kill()
                            process.wait(timeout=2)
                        process.stdout.close()
                    with self.lock:
                        self.process = None
                self.stopped.wait(1)
        finally:
            with self.lock:
                if not self.viewers or self.stopped.is_set():
                    self.frame = None


relays = {}


async def open_preview(room_id):
    if not available(room_id):
        raise HTTPException(503, "Camera chưa được cấu hình để xem từ xa.")
    relay = relays.setdefault(room_id, Relay(room_id))
    relay.acquire()
    try:
        deadline = time.monotonic() + 12
        while time.monotonic() < deadline:
            if relay.latest()[1]:
                return relay
            await asyncio.sleep(.1)
        raise HTTPException(503, "Chưa nhận được hình ảnh từ camera Pi. Vui lòng thử lại.")
    except BaseException:
        relay.release()
        raise


async def preview(relay, request, authorized):
    sequence = -1
    try:
        while not await request.is_disconnected() and authorized():
            current, frame = relay.latest()
            if not frame:
                break
            if current != sequence:
                sequence = current
                yield (b"--frame\r\nContent-Type: image/jpeg\r\nContent-Length: "
                       + str(len(frame)).encode() + b"\r\n\r\n" + frame + b"\r\n")
            await asyncio.sleep(.2)
    finally:
        relay.release()


def stop_all():
    for relay in relays.values():
        relay.stop()
