from pathlib import Path
from typing import Optional, Dict, Any
from .permissions import PermissionLevel, Role, ROLE_PERMISSIONS
from .face_auth import FaceAuthenticator
from ..core.event_bus import EventBus

class IdentityManager:
    def __init__(self, data_dir: Path, bus: EventBus):
        self.data_dir = data_dir
        self.bus = bus
        self.face_auth = FaceAuthenticator(data_dir / "identity")
        self.current_user: Optional[str] = None
        self.current_role: str = Role.GUEST
        self.current_level: int = PermissionLevel.CONVERSATION

        if not self.face_auth.known_faces:
            self.current_user = "Gokul"
            self.current_role = Role.ADMIN
            self.current_level = PermissionLevel.SYSTEM_ADMIN

    def authenticate_from_vision(self, face_roi) -> bool:
        user = self.face_auth.authenticate(face_roi)
        if user:
            return self.set_user(user)
        return False

    def set_user(self, username: str) -> bool:
        if username == self.current_user:
            return True
            
        if username in self.face_auth.known_faces or (username == "Gokul" and not self.face_auth.known_faces):
            self.current_user = username
            if username in self.face_auth.known_faces:
                self.current_role = self.face_auth.known_faces[username]["role"]
            else:
                self.current_role = Role.ADMIN
            
            self.current_level = ROLE_PERMISSIONS.get(self.current_role, PermissionLevel.CONVERSATION)
            
            self.bus.publish("identity.changed", {
                "user": self.current_user,
                "role": self.current_role,
                "level": self.current_level
            }, "identity_manager")
            return True
        return False
        
    def has_permission(self, required_level: int) -> bool:
        return self.current_level >= required_level

    def register_user(self, username: str, role: str, face_roi) -> bool:
        if self.current_level < PermissionLevel.SYSTEM_ADMIN:
            return False
        self.face_auth.register_face(username, role, face_roi)
        return True
        
    def get_state(self) -> Dict[str, Any]:
        return {
            "user": self.current_user,
            "role": self.current_role,
            "level": self.current_level
        }
