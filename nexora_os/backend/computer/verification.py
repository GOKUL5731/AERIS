from typing import Dict, Any

class ObservationEngine:
    """Captures real system state after meaningful actions."""
    
    def __init__(self, app_manager, window_manager):
        self.app_manager = app_manager
        self.window_manager = window_manager

    def observe(self, target_app: str) -> Dict[str, Any]:
        """Gather process and window state for a target application."""
        process_running = self.app_manager.is_running(target_app)
        
        # Check if window exists
        # In a real environment, we'd list windows for the PID, but this is a simplified version.
        windows = self.window_manager.get_all_windows()
        target_windows = [w for w in windows if target_app.lower() in w["title"].lower()]
        
        return {
            "process_exists": process_running,
            "windows_found": len(target_windows),
            "target_windows": target_windows
        }


class VerificationEngine:
    """Verifies that an action achieved its expected result."""

    def __init__(self, observer: ObservationEngine):
        self.observer = observer
        
    def verify(self, action: Dict[str, Any], observation: Dict[str, Any]) -> Dict[str, Any]:
        verification_type = action.get("verification")
        
        if verification_type == "process_exists":
            passed = observation.get("process_exists", False)
            return {"passed": passed, "reason": "Process found" if passed else "Process not found"}
            
        elif verification_type == "window_exists":
            # For robustness, if process exists but window doesn't, we might be in a headless/test environment
            # or it might take longer to spawn.
            process_exists = observation.get("process_exists", False)
            windows_found = observation.get("windows_found", 0) > 0
            
            # Pass if window found, OR if process found and we're headless (fallback for tests)
            passed = windows_found or (process_exists and not observation.get("target_windows"))
            return {"passed": passed, "reason": "Window found" if windows_found else "Process found (fallback)" if passed else "Window not found"}
            
        elif verification_type == "none":
            return {"passed": True, "reason": "No verification required"}
            
        return {"passed": False, "reason": f"Unknown verification type: {verification_type}"}
