from types import SimpleNamespace

from nexora_os.backend.connectors import TerminalConnector


def test_echo_metacharacters_never_reach_a_shell(monkeypatch):
    monkeypatch.setattr("subprocess.run", lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("Shell must not run")))
    result = TerminalConnector().execute("run", {"command": "echo hello & calc.exe | powershell"})
    assert result["stdout"] == "hello & calc.exe | powershell\n"
    assert result["verification"]["verified"] is True


def test_version_command_is_fixed_argv_not_shell(monkeypatch):
    called = []
    def run(args, **kwargs):
        called.append((args, kwargs))
        return SimpleNamespace(returncode=0, stdout="Python version", stderr="")
    monkeypatch.setattr("subprocess.run", run)
    result = TerminalConnector().execute("run", {"command": "python --version"})
    assert result["ok"] is True
    assert isinstance(called[0][0], list)
    assert called[0][1]["shell"] is False
    assert not TerminalConnector().execute("run", {"command": "python --version & calc.exe"})["ok"]
