from __future__ import annotations

import asyncio
from typing import Any

try:
    from nexora_os import edge_agent
except ModuleNotFoundError:
    import edge_agent


class LocalScreenObserver:
    """Use the Edge sensor locally without starting its cloud polling loop."""

    goal_id: str | None = None

    async def screen(self, ocr: bool = True) -> dict[str, Any]:
        return await asyncio.to_thread(edge_agent.observe_screen_semantics)

    async def act(self, command: str, target: str = "") -> dict[str, Any]:
        task = {
            'goal_id': self.goal_id,
            "command": command,
            "actions": [{"type": "visual.autonomous", "command": command, "target": target}],
        }
        def execute():
            import uiautomation as auto
            with auto.UIAutomationInitializerInThread():
                return edge_agent.execute_task(task)
        return await asyncio.to_thread(execute)
