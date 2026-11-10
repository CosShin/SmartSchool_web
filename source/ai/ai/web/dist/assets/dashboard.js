"use strict";

(() => {
  const $ = (id) => document.getElementById(id);
  const video = $("camera-video"), canvas = $("overlay"), stage = $("video-stage");
  const ctx = canvas.getContext("2d");
  let config, reader, socket, latest, lastMetadata = 0, videoVersion = 0, wsVersion = 0;
  let retryTimer, stopped = false, presented = 0, lastVideoFrame = 0, lastFrames = 0;
  let lastFPSAt = performance.now(), retryDelay = 500;

  function badge(id, label, state) {
    $(id).textContent = label;
    $(id).className = `badge ${state}`;
  }

  function message(title, detail) {
    $("video-message").classList.remove("hidden");
    $("video-message").querySelector("strong").textContent = title;
    $("video-detail").textContent = detail;
  }

  function videoReady() {
    lastVideoFrame = performance.now();
    $("video-message").classList.add("hidden");
    badge("video-status", "WebRTC hoạt động", "good");
    $("video-size").textContent = `${video.videoWidth} × ${video.videoHeight}`;
  }

  function connectVideo() {
    const version = ++videoVersion;
    if (reader) reader.close();
    video.srcObject = null;
    presented = lastFrames = lastVideoFrame = 0;
    badge("video-status", "Đang kết nối video", "waiting");
    message("Đang mở luồng camera", "Kết nối tới MediaMTX qua WebRTC…");
    reader = new MediaMTXWebRTCReader({
      url: config.whep_url,
      onError: (error) => {
        if (version !== videoVersion || stopped) return;
        badge("video-status", "Video chưa sẵn sàng", "bad");
        message("Đang chờ luồng camera", String(error));
      },
      onTrack: (event) => {
        if (version !== videoVersion || stopped) return;
        video.srcObject = event.streams[0];
        video.play().catch(() => message("Browser đang tạm dừng video", "Nhấn Kết nối lại để phát."));
      },
    });
  }

  function emptyPeople(title, detail) {
    const box = document.createElement("div");
    box.className = "empty-state";
    const symbol = document.createElement("span"), heading = document.createElement("strong");
    const text = document.createElement("p");
    symbol.className = "empty-symbol";
    symbol.textContent = "◎";
    heading.textContent = title;
    text.textContent = detail;
    box.append(symbol, heading, text);
    $("people-list").replaceChildren(box);
  }

  function renderPeople(people) {
    if (!people.length) {
      emptyPeople("Chưa có người trong khung hình", "Bước vào trước camera để kiểm tra nhận diện.");
      return;
    }
    const rows = people.map((person) => {
      const face = person.face || {}, known = face.status === "known" && face.liveness?.status === "live" && face.identity_state === "confirmed";
      const pending = face.identity_state === "confirming";
      const name = known ? face.name : face.status === "spoof" ? "Nghi ảnh giả" : face.status === "liveness_rejected" ? "Chưa xác minh người thật" : pending ? "Đang xác nhận" : "Unknown";
      const row = document.createElement("div"), avatar = document.createElement("div");
      const info = document.createElement("div"), title = document.createElement("strong");
      const meta = document.createElement("small"), tag = document.createElement("span");
      row.className = "person-row";
      avatar.className = `avatar${known ? "" : " unrecognized"}`;
      avatar.textContent = known ? Array.from(name || "?").slice(0, 2).join("").toUpperCase() : "?";
      title.textContent = name;
      const score = Number.isFinite(face.similarity) ? ` · So khớp ${face.similarity.toFixed(2)}` : "";
      meta.textContent = `Track #${person.track_id}${score}`;
      info.className = "person-info";
      info.append(title, meta);
      tag.className = `person-tag${known ? "" : " pending"}`;
      tag.textContent = known ? (["held", "tracking"].includes(face.identity_state) ? "Theo dõi" : "Known") : "Chờ xác nhận";
      row.append(avatar, info, tag);
      return row;
    });
    $("people-list").replaceChildren(...rows);
  }

  function metadataFresh() {
    return latest && performance.now() - lastMetadata < 1800 && latest.camera?.online
      && (latest.metadata_age_seconds == null || latest.metadata_age_seconds < 2.5);
  }

  function renderMetadata() {
    if (!metadataFresh()) return;
    $("people-count").textContent = latest.people_count;
    $("known-count").textContent = latest.recognized_count;
    $("unknown-count").textContent = (latest.unknown_count || 0) + (latest.unrecognized_count || 0);
    const perf = latest.performance || {};
    $("camera-fps").textContent = Number(latest.camera.fps || 0).toFixed(1);
    $("yolo-ms").textContent = Number(perf.yolo_inference_ms || 0).toFixed(0);
    $("face-ms").textContent = Number(perf.face_inference_ms || 0).toFixed(0);
    const healthy = latest.ai?.yolo === "running" && ["running", "disabled"].includes(latest.ai?.face_recognition);
    badge("ai-status", healthy ? "AI trực tiếp" : "AI một phần", healthy ? "good" : "waiting");
    $("footer-status").textContent = `Room ${latest.room_id} · AI ${perf.device || "—"} · Chống ảnh giả: ${latest.liveness?.status === "running" ? "đã bật" : "chưa sẵn sàng"}`;
    renderPeople(Array.isArray(latest.people) ? latest.people : []);
  }

  function connectMetadata() {
    clearTimeout(retryTimer);
    const version = ++wsVersion;
    if (socket) socket.close();
    const url = new URL(config.metadata_path, location.href);
    url.protocol = location.protocol === "https:" ? "wss:" : "ws:";
    $("metadata-url").textContent = url.href;
    socket = new WebSocket(url.href);
    socket.onopen = () => { retryDelay = 500; };
    socket.onmessage = (event) => {
      if (version !== wsVersion || stopped) return;
      try {
        latest = JSON.parse(event.data);
        lastMetadata = performance.now();
        renderMetadata();
      } catch {
        badge("ai-status", "Metadata không hợp lệ", "bad");
      }
    };
    socket.onclose = () => {
      if (version !== wsVersion || stopped) return;
      badge("ai-status", "AI mất kết nối", "bad");
      retryTimer = setTimeout(connectMetadata, retryDelay);
      retryDelay = Math.min(retryDelay * 2, 5000);
    };
    socket.onerror = () => { if (version === wsVersion) socket.close(); };
  }

  function drawOverlay() {
    const rect = stage.getBoundingClientRect(), dpr = window.devicePixelRatio || 1;
    const width = Math.round(rect.width * dpr), height = Math.round(rect.height * dpr);
    if (canvas.width !== width || canvas.height !== height) {
      canvas.width = width;
      canvas.height = height;
    }
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, rect.width, rect.height);
    if ($("overlay-toggle").checked && metadataFresh() && video.readyState >= 2 && video.videoWidth) {
      const scale = Math.min(rect.width / video.videoWidth, rect.height / video.videoHeight);
      const vw = video.videoWidth * scale, vh = video.videoHeight * scale;
      const ox = (rect.width - vw) / 2, oy = (rect.height - vh) / 2;
      for (const person of latest.people || []) {
        const b = person.bbox;
        if (!b || ![b.x, b.y, b.w, b.h].every(Number.isFinite)) continue;
        const x = ox + b.x * vw, y = oy + b.y * vh, bw = b.w * vw, bh = b.h * vh;
        const face = person.face || {}, known = face.status === "known" && face.liveness?.status === "live" && face.identity_state === "confirmed";
        const color = known ? "#4ee0b7" : face.status === "spoof" ? "#f57575" : "#f0bc74";
        ctx.strokeStyle = color;
        ctx.lineWidth = 2;
        ctx.setLineDash(person.observed ? [] : [6, 4]);
        ctx.strokeRect(x, y, bw, bh);
        ctx.setLineDash([]);
        const name = known ? face.name : face.status === "spoof" ? "Nghi ảnh giả" : face.status === "liveness_rejected" ? "Chưa xác minh người thật" : face.identity_state === "confirming" ? "Đang xác nhận" : "Unknown";
        const label = `${name} · #${person.track_id}`;
        ctx.font = "600 13px 'Segoe UI', sans-serif";
        const tw = ctx.measureText(label).width + 16;
        const lx = Math.max(ox, Math.min(x, ox + vw - tw));
        const ly = Math.max(oy, y - 27);
        ctx.fillStyle = "rgba(5, 18, 24, .9)";
        ctx.fillRect(lx, ly, tw, 25);
        ctx.fillStyle = color;
        ctx.fillText(label, lx + 8, ly + 17);
      }
    }
    if (!stopped) requestAnimationFrame(drawOverlay);
  }

  video.addEventListener("playing", videoReady);
  video.addEventListener("loadedmetadata", videoReady);
  if (video.requestVideoFrameCallback) {
    const onFrame = (_now, metadata) => {
      presented = metadata.presentedFrames;
      videoReady();
      if (!stopped) video.requestVideoFrameCallback(onFrame);
    };
    video.requestVideoFrameCallback(onFrame);
  } else {
    video.addEventListener("timeupdate", videoReady);
  }
  $("reconnect").addEventListener("click", () => { connectVideo(); connectMetadata(); });
  $("fullscreen").addEventListener("click", () => {
    if (document.fullscreenElement) document.exitFullscreen().catch(() => {});
    else stage.requestFullscreen().catch(() => {});
  });
  window.addEventListener("beforeunload", () => {
    stopped = true;
    videoVersion++;
    wsVersion++;
    clearTimeout(retryTimer);
    if (reader) reader.close();
    if (socket) socket.close();
  });
  setInterval(() => {
    $("clock").textContent = new Intl.DateTimeFormat("vi-VN", {
      hour: "2-digit", minute: "2-digit", second: "2-digit", timeZone: "Asia/Ho_Chi_Minh",
    }).format(new Date());
    const now = performance.now();
    const frames = video.getVideoPlaybackQuality?.().totalVideoFrames ?? presented;
    const fps = Math.max(0, frames - lastFrames) / Math.max((now - lastFPSAt) / 1000, .001);
    lastFrames = frames;
    lastFPSAt = now;
    $("video-fps").textContent = video.readyState >= 2 ? fps.toFixed(1) : "—";
    $("decoded-frames").textContent = String(frames);
    $("metadata-age").textContent = latest ? `${((latest.metadata_age_seconds || 0) + (now - lastMetadata) / 1000).toFixed(1)} s` : "—";
    if (!metadataFresh() && latest) {
      badge("ai-status", latest.camera?.online ? "AI đang chờ dữ liệu" : "Camera offline", "waiting");
      for (const id of ["people-count", "known-count", "unknown-count"]) $(id).textContent = "—";
      emptyPeople("Đang chờ cập nhật AI", "Kiểm tra camera và kết nối metadata.");
    }
    if (!document.hidden && lastVideoFrame && now - lastVideoFrame > 4000) {
      badge("video-status", "Video đang gián đoạn", "waiting");
      message("Video đang gián đoạn", "Đang chờ frame mới từ MediaMTX. Có thể nhấn Kết nối lại.");
    }
  }, 1000);

  async function start() {
    const response = await fetch("/api/dashboard/config", { cache: "no-store" });
    if (!response.ok) throw new Error("Không đọc được cấu hình dashboard");
    config = await response.json();
    $("room").textContent = config.room_id;
    $("whep-url").textContent = config.whep_url;
    connectVideo();
    connectMetadata();
    requestAnimationFrame(drawOverlay);
  }
  start().catch((error) => {
    badge("video-status", "Chưa kết nối", "bad");
    message("Không mở được dashboard", String(error));
  });
})();
