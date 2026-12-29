import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from backend.initiative import Initiative, Movement, Situation


def test_walk_rest_and_return_without_input():
    motion = Movement(0)
    assert motion.choose(4, False, False, 980, 0, 1000) is None
    assert motion.choose(5, False, False, 980, 0, 1000) == ("walk", -1)
    assert motion.choose(7, False, False, 760, 0, 1000) == ("sit", 0)
    assert motion.choose(55, False, False, 760, 0, 1000) == ("walk", 1)
    assert motion.choose(57, False, False, 982, 0, 1000) == ("stand", 0)


def test_hover_and_manual_control_take_priority():
    motion = Movement(0)
    assert motion.choose(5, False, True, 0, 0, 1000) is None
    assert motion.choose(6, False, False, 0, 0, 1000) == ("walk", 1)
    assert motion.choose(7, False, True, 80, 0, 1000) == ("stand", 0)
    motion.override(8)
    assert motion.choose(97, False, False, 80, 0, 1000) is None
    assert motion.choose(100, True, False, 80, 0, 1000) == ("sit", 0)


def test_announcement_priority_and_backoff():
    agent = Initiative()
    state = Situation(battery=10, due=(4,5))
    assert 'reminders' in agent.decide(0,state)['message']
    assert not agent.decide(15,state)
    assert 'battery' in agent.decide(21,state)['message']
    assert not agent.decide(300,state)
    assert 'reminders' in agent.decide(310,Situation(due=(4,5,6)))['message']


def test_quiet_busy_and_disabled_do_not_consume_due_events():
    agent = Initiative()
    assert not agent.decide(0,Situation(quiet=True,due=(1,)))
    assert not agent.decide(30,Situation(due=(1,)),busy=True)
    agent.enabled=False
    assert not agent.decide(90,Situation(due=(1,)))
    agent.enabled=True
    assert "reminder" in agent.decide(100,Situation(due=(1,)))["message"]


def test_focus_and_return_are_not_timer_spam():
    agent=Initiative()
    assert "2 open tasks" in agent.decide(0,Situation(tasks=2))["message"]
    for tick in range(4,1500,4):
        assert not agent.decide(tick,Situation(working=True))
    assert "stretch" in agent.decide(1500,Situation(working=True))["message"]
    assert not agent.decide(1810,Situation(idle=310))
    assert "Welcome back" in agent.decide(1820,Situation())["message"]
    assert not agent.decide(1830,Situation())
