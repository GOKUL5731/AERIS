"""Late input authorization; malformed stop state is not permission to act."""
import json
from pathlib import Path

STOP_FILE = Path(__file__).parent / 'data' / 'emergency_stop.json'


class InputBlocked(ValueError):
    pass


def assert_local_input_allowed():
    try:
        state = json.loads(STOP_FILE.read_text(encoding='utf-8'))
    except FileNotFoundError:
        return
    except (OSError, ValueError) as exc:
        raise InputBlocked('Emergency-stop state is unreadable; input blocked') from exc
    if not isinstance(state, dict) or type(state.get('active')) is not bool:
        raise InputBlocked('Emergency-stop state is invalid; input blocked')
    if state['active']:
        raise InputBlocked('Emergency stop is active; input blocked')
