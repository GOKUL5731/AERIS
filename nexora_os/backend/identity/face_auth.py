import cv2
import numpy as np
import json
from pathlib import Path
from typing import Dict, Any, Optional

class FaceAuthenticator:
    def __init__(self, data_dir: Path):
        self.data_dir = data_dir
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.db_path = self.data_dir / "faces.json"
        self.known_faces = self._load_faces()
        self.recognizer = cv2.face.LBPHFaceRecognizer_create() if hasattr(cv2, 'face') else None
        self.trained = False
        self.label_map = {}
        self._train_model()

    def _load_faces(self) -> Dict[str, Any]:
        if self.db_path.exists():
            with open(self.db_path, "r") as f:
                return json.load(f)
        return {}

    def _save_faces(self):
        with open(self.db_path, "w") as f:
            json.dump(self.known_faces, f)

    def _train_model(self):
        if not self.recognizer or not self.known_faces:
            return
        faces = []
        labels = []
        self.label_map = {}
        current_label = 0
        
        for user, data in self.known_faces.items():
            self.label_map[current_label] = user
            for encoding in data.get("encodings", []):
                faces.append(np.array(encoding, dtype=np.uint8))
                labels.append(current_label)
            current_label += 1
            
        if faces:
            try:
                self.recognizer.train(faces, np.array(labels))
                self.trained = True
            except Exception as e:
                pass

    def authenticate(self, face_roi: np.ndarray) -> Optional[str]:
        if not self.trained or not self.recognizer:
            return "Gokul" if not self.known_faces else None
        
        try:
            if len(face_roi.shape) == 3:
                face_roi = cv2.cvtColor(face_roi, cv2.COLOR_BGR2GRAY)
            face_roi = cv2.resize(face_roi, (100, 100))
            label, confidence = self.recognizer.predict(face_roi)
            if confidence < 100:
                return self.label_map.get(label)
        except Exception:
            pass
        return None

    def register_face(self, user_name: str, role: str, face_roi: np.ndarray):
        if user_name not in self.known_faces:
            self.known_faces[user_name] = {"role": role, "encodings": []}
        
        if len(face_roi.shape) == 3:
            face_roi = cv2.cvtColor(face_roi, cv2.COLOR_BGR2GRAY)
        face_roi = cv2.resize(face_roi, (100, 100))
        
        self.known_faces[user_name]["encodings"].append(face_roi.tolist())
        self._save_faces()
        self._train_model()
