from __future__ import annotations

import argparse
import math
import time
from collections import deque


def main() -> int:
    parser = argparse.ArgumentParser(description="AERIS local vision overlay")
    parser.add_argument("--label", default="Gokul", help="Name label to draw on the tracked box")
    parser.add_argument("--camera", type=int, default=0, help="Camera index")
    parser.add_argument("--enable-pointer", action="store_true", help="Enable hand-controlled pointer if MediaPipe and pyautogui are available")
    args = parser.parse_args()

    try:
        import cv2
    except Exception as exc:
        print(f"AERIS vision requires OpenCV. Install opencv-python first. Error: {exc}")
        return 2

    try:
        import mediapipe as mp  # type: ignore
        if not hasattr(mp, "solutions") or not hasattr(mp.solutions, "hands"):
            print("AERIS vision: MediaPipe is installed but hand solutions are unavailable; using camera/face fallback.")
            mp = None
    except Exception as exc:
        print(f"AERIS vision: MediaPipe unavailable; using camera/face fallback. Error: {exc}")
        mp = None

    try:
        import pyautogui  # type: ignore
    except Exception:
        pyautogui = None

    cap = cv2.VideoCapture(args.camera, cv2.CAP_DSHOW)
    if not cap.isOpened():
        cap = cv2.VideoCapture(args.camera)
    if not cap.isOpened():
        print("AERIS vision could not open the camera. Check Windows camera permission or choose another camera index.")
        return 1

    cap.set(cv2.CAP_PROP_FRAME_WIDTH, 1280)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 720)
    cap.set(cv2.CAP_PROP_FPS, 60)
    cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)

    face_cascade = None
    # OpenCV builds differ: some lightweight/OpenCV 5 packages omit the
    # legacy Haar cascade API. Face boxes are optional for the overlay, so
    # keep camera and hand tracking available when that detector is absent.
    cascade_type = getattr(cv2, "CascadeClassifier", None)
    cascade_data = getattr(getattr(cv2, "data", None), "haarcascades", None)
    if cascade_type and cascade_data:
        cascade_path = cascade_data + "haarcascade_frontalface_default.xml"
        try:
            candidate = cascade_type(cascade_path)
            if not candidate.empty():
                face_cascade = candidate
        except Exception as exc:
            print(f"AERIS vision: face detector unavailable; continuing without face boxes. Error: {exc}")

    hands = None
    mp_draw = None
    if mp is not None:
        try:
            hands = mp.solutions.hands.Hands(
                static_image_mode=False,
                max_num_hands=1,
                model_complexity=0,
                min_detection_confidence=0.55,
                min_tracking_confidence=0.55,
            )
            mp_draw = mp.solutions.drawing_utils
        except Exception as exc:
            print(f"AERIS vision: hand tracking initialization failed; using camera/face fallback. Error: {exc}")
            hands = None
            mp_draw = None

    pointer_enabled = bool(args.enable_pointer and hands is not None and pyautogui is not None)
    pointer_history: deque[tuple[float, float]] = deque(maxlen=5)
    click_ready = True
    last_click_at = 0.0
    last_frame_at = time.perf_counter()
    fps = 0.0

    window_name = "AERIS Vision Grounding"
    cv2.namedWindow(window_name, cv2.WINDOW_NORMAL)
    cv2.resizeWindow(window_name, 960, 540)

    print("AERIS vision overlay started. Press Q to quit. Press H to toggle pointer control.")

    while True:
        ok, frame = cap.read()
        if not ok:
            time.sleep(0.03)
            continue

        frame = cv2.flip(frame, 1)
        h, w = frame.shape[:2]
        now = time.perf_counter()
        delta = max(0.001, now - last_frame_at)
        last_frame_at = now
        fps = (fps * 0.85) + ((1.0 / delta) * 0.15)

        faces = ()
        if face_cascade is not None:
            gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
            faces = face_cascade.detectMultiScale(gray, scaleFactor=1.12, minNeighbors=5, minSize=(80, 80))
        if len(faces):
            x, y, fw, fh = sorted(faces, key=lambda box: box[2] * box[3], reverse=True)[0]
            cv2.rectangle(frame, (x, y), (x + fw, y + fh), (116, 255, 235), 2)
            cv2.rectangle(frame, (x, max(0, y - 34)), (x + max(150, fw), y), (18, 44, 49), -1)
            cv2.putText(frame, args.label, (x + 10, max(22, y - 10)), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (180, 255, 245), 2, cv2.LINE_AA)
        else:
            cv2.putText(frame, f"{args.label}: no face box yet", (24, 84), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (160, 210, 220), 2, cv2.LINE_AA)

        hand_status = "hand tracking: fallback mode"
        if hands is not None:
            try:
                rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
                result = hands.process(rgb)
                if result.multi_hand_landmarks:
                    hand_status = "hand: detected"
                    landmarks = result.multi_hand_landmarks[0]
                    if mp_draw is not None and mp is not None:
                        mp_draw.draw_landmarks(frame, landmarks, mp.solutions.hands.HAND_CONNECTIONS)
                    index_tip = landmarks.landmark[8]
                    thumb_tip = landmarks.landmark[4]
                    ix, iy = int(index_tip.x * w), int(index_tip.y * h)
                    tx, ty = int(thumb_tip.x * w), int(thumb_tip.y * h)
                    cv2.circle(frame, (ix, iy), 9, (80, 255, 140), -1)
                    pinch = math.dist((ix, iy), (tx, ty))
                    hand_status = f"hand: detected | pinch {int(pinch)}"

                    if pointer_enabled:
                        screen_w, screen_h = pyautogui.size()
                        px = max(0, min(screen_w - 1, index_tip.x * screen_w))
                        py = max(0, min(screen_h - 1, index_tip.y * screen_h))
                        pointer_history.append((px, py))
                        avg_x = sum(p[0] for p in pointer_history) / len(pointer_history)
                        avg_y = sum(p[1] for p in pointer_history) / len(pointer_history)
                        pyautogui.moveTo(avg_x, avg_y, duration=0)
                        if pinch < 34 and click_ready and now - last_click_at > 0.8:
                            pyautogui.click()
                            click_ready = False
                            last_click_at = now
                        elif pinch >= 48:
                            click_ready = True
                        hand_status += " | pointer: on"
                    else:
                        hand_status += " | pointer: off"
            except Exception as exc:
                hand_status = "hand tracking: disabled after runtime error"
                print(f"AERIS vision: hand tracking disabled after runtime error: {exc}")
                hands.close()
                hands = None
                pointer_enabled = False

        cv2.rectangle(frame, (14, 12), (min(w - 14, 620), 118), (8, 15, 20), -1)
        cv2.putText(frame, "AERIS Vision Grounding", (28, 44), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (116, 255, 235), 2, cv2.LINE_AA)
        cv2.putText(frame, f"FPS: {fps:0.1f}", (28, 74), cv2.FONT_HERSHEY_SIMPLEX, 0.65, (220, 240, 245), 2, cv2.LINE_AA)
        cv2.putText(frame, hand_status, (28, 104), cv2.FONT_HERSHEY_SIMPLEX, 0.58, (180, 220, 225), 2, cv2.LINE_AA)
        cv2.putText(frame, "Q quit | H pointer toggle", (w - 300, h - 24), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (180, 220, 225), 2, cv2.LINE_AA)

        cv2.imshow(window_name, frame)
        key = cv2.waitKey(1) & 0xFF
        if key == ord("q"):
            break
        if key == ord("h"):
            pointer_enabled = not pointer_enabled and bool(hands is not None and pyautogui is not None)

    cap.release()
    cv2.destroyAllWindows()
    if hands is not None:
        hands.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
