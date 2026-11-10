import cv2


def draw_debug(frame, result: dict, enrollment: dict | None = None):
    canvas = frame.copy()
    height, width = canvas.shape[:2]
    labels = []
    for person in result.get("people", []):
        bbox = person["bbox"]
        start = (int(bbox["x"] * width), int(bbox["y"] * height))
        end = (int((bbox["x"] + bbox["w"]) * width),
               int((bbox["y"] + bbox["h"]) * height))
        color = (60, 220, 80) if person["observed"] else (0, 190, 255)
        cv2.rectangle(canvas, start, end, color, 2)
        label = f"Person #{person['track_id']} {person['person_confidence']:.0%}"
        face = person.get("face", {})
        if face.get("detected") or face.get("status") == "known":
            label = f"{face['name']} | Track #{person['track_id']}"
            if face.get("identity_state") == "held":
                label += " | giu ten tam"
            elif face.get("identity_state") == "tracking":
                label += " | dang theo doi"
            elif face.get("identity_state") == "confirming":
                label = f"Dang xac nhan | Track #{person['track_id']}"
            elif face.get("similarity") is not None:
                label += f" | Similarity {face['similarity']:.2f}"
            fb = face.get("bbox")
            if fb:
                cv2.rectangle(canvas, (int(fb["x"] * width), int(fb["y"] * height)),
                              (int((fb["x"] + fb["w"]) * width),
                               int((fb["y"] + fb["h"]) * height)), (255, 190, 80), 1)
        if not person["observed"]:
            label += " (held)"
        labels.append((label, start, color))
    for detection in result.get("detections", []):
        x1, y1, x2, y2 = (int(v) for v in detection["bbox_pixels"])
        cv2.rectangle(canvas, (x1, y1), (x2, y2), (60, 220, 80), 2)
        cv2.putText(canvas, f"Person {detection['person_confidence']:.0%}",
                    (x1, max(20, y1 - 8)), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (60, 220, 80), 2)
    perf = result.get("performance", {})
    lines = [
        f"People: {result.get('people_count', 0)} | "
        f"FPS: {result.get('camera', {}).get('fps', 0):.1f}",
        f"YOLO: {perf.get('yolo_inference_ms', 0):.1f}ms | {perf.get('device', 'none')} | "
        f"Face: {perf.get('face_inference_ms', 0):.1f}ms",
        f"Face: {result.get('ai', {}).get('face_recognition', 'disabled')} | "
        f"Known: {result.get('recognized_count', 0)} Unknown: {result.get('unknown_count', 0)}",
        "Q: quit camera and service",
    ]
    if enrollment is not None:
        lines[-1] = "R: dang ky khuon mat | Esc: huy chup | Q: thoat"
    cv2.rectangle(canvas, (0, 0), (min(width, 720), 125), (20, 20, 20), -1)
    for index, text in enumerate(lines):
        cv2.putText(canvas, text, (12, 25 + index * 28),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.65, (245, 245, 245), 2)
    for label, start, color in labels:
        (text_width, _), _ = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, 0.6, 2)
        x = max(0, min(start[0], width - text_width - 8))
        y = min(height - 10, max(150 if x < 720 else 22, start[1] + 22))
        cv2.rectangle(canvas, (x, y - 22), (min(width, x + text_width + 8), y + 5),
                      (20, 20, 20), -1)
        cv2.putText(canvas, label, (x + 4, y), cv2.FONT_HERSHEY_SIMPLEX, 0.6, color, 2)
    if enrollment and enrollment["state"] != "idle":
        color = (70, 230, 90) if enrollment["state"] == "completed" else (0, 210, 255)
        cv2.rectangle(canvas, (0, height - 65), (width, height), (20, 20, 20), -1)
        progress = (f"Dang ky: {enrollment['captured']}/{enrollment['target_samples']} "
                    f"| {enrollment['state']}")
        cv2.putText(canvas, progress, (12, height - 40), cv2.FONT_HERSHEY_SIMPLEX, 0.65, color, 2)
        cv2.putText(canvas, enrollment["message"][:100], (12, height - 13),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.55, color, 1)
    return canvas
