"""On-device landmarks, expressions and gestures. No recording or identity database."""
from functools import lru_cache
from pathlib import Path
from threading import Lock
import math

ASSETS = Path(__file__).resolve().parent / "vision/assets"
LOCK = Lock()


@lru_cache(maxsize=1)
def models():
    from mediapipe.tasks.python import BaseOptions, vision
    face = vision.FaceLandmarker.create_from_options(vision.FaceLandmarkerOptions(
        base_options=BaseOptions(model_asset_path=str(ASSETS/"face_landmarker.task")),
        num_faces=2, output_face_blendshapes=True, min_face_detection_confidence=.5))
    hand = vision.GestureRecognizer.create_from_options(vision.GestureRecognizerOptions(
        base_options=BaseOptions(model_asset_path=str(ASSETS/"gesture_recognizer.task")),
        num_hands=2, min_hand_detection_confidence=.5))
    return face, hand


@lru_cache(maxsize=1)
def matcher():
    import cv2
    return cv2.FaceRecognizerSF.create(str(ASSETS/"sface.onnx"), "")


def expression(weights):
    if (weights.get("mouthSmileLeft",0)+weights.get("mouthSmileRight",0))*.5>.47:
        return "Smile"
    if weights.get("jawOpen",0)>.46:
        return "Mouth open"
    if weights.get("browInnerUp",0)>.58:
        return "Raised brows"
    if min(weights.get("eyeBlinkLeft",0),weights.get("eyeBlinkRight",0))>.52:
        return "Eyes closed"
    return "Neutral"


def describe_face(points, weights):
    left,right,nose=points[33],points[263],points[1]
    center=(left.x+right.x)/2
    span=max(.03,abs(right.x-left.x))
    tilt=math.atan2((right.y-left.y)*.75,right.x-left.x)
    yaw=(nose.x-center)/span
    pitch=(nose.y-(left.y+right.y)/2)/span
    pose = ("Tilted" if abs(tilt)>.2 else "Left" if yaw>.23 else "Right" if yaw<-.23
            else "Up" if pitch<.23 else "Down" if pitch>.85 else "Forward")
    return dict(x=1-2*center,y=1-left.y-right.y,tilt=round(tilt,3),pose=pose,
                expression=expression(weights))


def face_vector(rgb):
    import cv2
    import numpy as np
    from backend.live_conversation import detector
    resized=cv2.resize(cv2.cvtColor(rgb,cv2.COLOR_RGB2BGR),(256,192))
    _,boxes=detector().detect(resized)
    if boxes is None or len(boxes)!=1:
        return None
    model=matcher()
    features=model.feature(model.alignCrop(resized,boxes[0])).ravel()
    return (features/max(float(np.linalg.norm(features)),1e-8)).round(6).tolist()


def analyze(raw, match=False):
    import numpy as np
    import mediapipe as mp
    from backend.live_conversation import CAMERA_LOCK
    rgb=np.frombuffer(raw,dtype=np.uint8).reshape(240,320,3)
    image=mp.Image(image_format=mp.ImageFormat.SRGB,data=np.ascontiguousarray(rgb))
    with LOCK:
        face_model, hand_model=models()
        faces=face_model.detect(image)
        hands=hand_model.recognize(image)
        count=len(faces.face_landmarks)
        result={"face":None,"count":count,"hands":[]}
        if count:
            i=max(range(count),key=lambda j:abs(faces.face_landmarks[j][33].x-faces.face_landmarks[j][263].x))
            weights={c.category_name:c.score for c in faces.face_blendshapes[i]}
            result["face"]=describe_face(faces.face_landmarks[i],weights)
            if match and count==1:
                with CAMERA_LOCK:
                    result["vector"]=face_vector(rgb)
        for landmarks,gestures in zip(hands.hand_landmarks,hands.gestures):
            top=gestures[0] if gestures else None
            gesture=top.category_name if top and top.score>=.65 else "None"
            result["hands"].append({"x":1-landmarks[9].x,"y":landmarks[9].y,"gesture":gesture})
        return result
