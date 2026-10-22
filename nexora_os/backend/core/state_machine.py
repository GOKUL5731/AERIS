import time
from typing import Dict, Any

class AERISState:
    OFFLINE = "OFFLINE"
    STARTING = "STARTING"
    IDLE = "IDLE"
    LISTENING = "LISTENING"
    UNDERSTANDING = "UNDERSTANDING"
    RECALLING = "RECALLING"
    THINKING = "THINKING"
    PLANNING = "PLANNING"
    WAITING_FOR_PERMISSION = "WAITING_FOR_PERMISSION"
    EXECUTING = "EXECUTING"
    OBSERVING = "OBSERVING"
    VERIFYING = "VERIFYING"
    SPEAKING = "SPEAKING"
    LEARNING = "LEARNING"
    SUCCESS = "SUCCESS"
    DEGRADED = "DEGRADED"
    ERROR = "ERROR"
    SLEEP = "SLEEP"

class StateMachine:
    """Canonical state manager for AERIS."""

    def __init__(self, bus):
        self.bus = bus
        self.current_state = AERISState.OFFLINE
        self.last_updated = time.time()
        
    def transition(self, new_state: str, context: Dict[str, Any] = None):
        if self.current_state == new_state:
            return
            
        old_state = self.current_state
        self.current_state = new_state
        self.last_updated = time.time()
        
        payload = {
            "old_state": old_state,
            "new_state": new_state,
            "timestamp": self.last_updated,
            "context": context or {}
        }
        
        if self.bus:
            self.bus.publish("aeris.state.changed", payload, source="state_machine")
            
    def get_state(self) -> str:
        return self.current_state
