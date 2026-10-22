import pytest
from types import SimpleNamespace
from nexora_os.visible_controls import VisibleControls


class Control:
    IsOffscreen = False
    IsPassword = False
    IsEnabled = True
    IsReadOnly = False
    ControlTypeName = "EditControl"
    Value = ""
    def __init__(self, name, children=None):
        self.Name = name
        self.children = children or []
        self.clicks = 0
    def GetChildren(self): return self.children
    def GetValuePattern(self): return self
    def SetValue(self, text): self.Value = text
    def SetActive(self): pass
    def Click(self, **kwargs): self.clicks += 1


class Automation:
    def __init__(self, root): self.root = root
    def GetRootControl(self): return self.root


def setup(children):
    window = Control("Canva - Design", children)
    return VisibleControls(Automation(Control("Desktop", [window]))), window


def test_fill_reads_back_value_and_preserves_case():
    field = Control("Font size")
    runtime, _ = setup([field])
    result = runtime.execute({"type": "ui.fill", "target": "Canva", "name": "Font size", "text": "42"})
    assert result["verification"]["verified"]
    assert field.Value == "42"


def test_append_preserves_existing_text_and_reads_back():
    editor = Control("Editor")
    editor.Value = "Existing\n"
    runtime, _ = setup([editor])
    result = runtime.execute({"type": "ui.append", "target": "Canva", "text": "New\n"})
    assert result["ok"]
    assert editor.Value == "Existing\nNew\n"


def test_append_blocks_ambiguous_editors():
    runtime, _ = setup([Control("Search"), Control("Editor")])
    with pytest.raises(ValueError, match="unique"):
        runtime.execute({"type": "ui.append", "target": "Canva", "text": "x"})


def test_append_does_not_report_success_on_readback_mismatch():
    editor = Control("Editor")
    editor.SetValue = lambda text: None
    runtime, _ = setup([editor])
    assert not runtime.execute({"type": "ui.append", "target": "Canva", "text": "x"})["ok"]


def test_duplicate_control_never_clicked():
    controls = [Control("Save"), Control("Save")]
    runtime, _ = setup(controls)
    with pytest.raises(ValueError, match="ambiguous"):
        runtime.execute({"type": "ui.click", "target": "Canva", "name": "Save", "expect_visible": "Saved"})
    assert all(c.clicks == 0 for c in controls)


def test_password_controls_are_excluded():
    field = Control("Password")
    field.IsPassword = True
    runtime, _ = setup([field])
    assert all(c["name"] != "Password" for c in runtime.inspect("Canva")["controls"])


def test_click_requires_new_postcondition_before_acting():
    button = Control("Save")
    runtime, _ = setup([button, Control("Saved")])
    for expected in ("", "Saved"):
        with pytest.raises(ValueError):
            runtime.execute({"type": "ui.click", "target": "Canva", "name": "Save", "expect_visible": expected})
    assert button.clicks == 0


def test_successful_click_observes_new_control():
    button = Control("Save")
    runtime, window = setup([button])
    button.Click = lambda **kwargs: window.children.append(Control("Saved"))
    result = runtime.execute({"type": "ui.click", "target": "Canva", "name": "Save", "expect_visible": "Saved"})
    assert result["ok"]


def test_click_verifies_existing_result_value_transition():
    button, display = Control("Evaluate"), Control("Result")
    display.Value = "0"
    runtime, _ = setup([button, display])
    button.Click = lambda **kwargs: setattr(display, "Value", "12")
    result = runtime.execute({"type": "ui.click", "target": "Canva", "name": "Evaluate",
                              "expect_value": {"name": "Result", "value": "12"}})
    assert result["ok"] is True
    assert result["verification"]["method"] == "uia_expected_value_transition"


@pytest.mark.parametrize("expected", [None, {}, {"name": "Result", "value": 12},
    {"name": "Result", "value": "12", "extra": True}])
def test_invalid_value_contract_never_clicks(expected):
    button, display = Control("Evaluate"), Control("Result")
    runtime, _ = setup([button, display])
    with pytest.raises(ValueError):
        runtime.execute({"type": "ui.click", "target": "Canva", "name": "Evaluate", "expect_value": expected})
    assert button.clicks == 0


def test_existing_result_does_not_prove_a_new_action():
    button, display = Control("Evaluate"), Control("Result")
    display.Value = "12"
    runtime, _ = setup([button, display])
    with pytest.raises(ValueError, match="already present"):
        runtime.activate("Canva", "Evaluate", expect_value={"name": "Result", "value": "12"})
    assert button.clicks == 0


def test_value_readback_mismatch_is_uncertain_not_success(monkeypatch):
    from nexora_os import visible_controls
    button, display = Control("Evaluate"), Control("Result")
    display.Value = "0"
    runtime, _ = setup([button, display])
    clock = iter([0, 0, 5])
    monkeypatch.setattr(visible_controls.time, "monotonic", lambda: next(clock))
    runtime.controls = lambda window: ([button, display], False)
    monkeypatch.setattr(visible_controls.time, "sleep", lambda seconds: None)
    result = runtime.activate("Canva", "Evaluate", expect_value={"name": "Result", "value": "12"})
    assert button.clicks == 1
    assert result["input_sent"] is True
    assert result["verification"]["verified"] is False


def test_result_control_without_value_pattern_blocks_before_click():
    button, display = Control("Evaluate"), Control("Result")
    display.GetValuePattern = lambda: None
    runtime, _ = setup([button, display])
    with pytest.raises(ValueError, match="readable value"):
        runtime.activate("Canva", "Evaluate", expect_value={"name": "Result", "value": "12"})
    assert button.clicks == 0


def test_label_transition_uses_stable_id_not_old_name():
    button, label = Control("Evaluate"), Control("Display is 0")
    label.AutomationId = "results"
    label.ControlTypeName = "TextControl"
    runtime, _ = setup([button, label])
    button.Click = lambda **kwargs: setattr(label, "Name", "Display is 12")
    result = runtime.execute({"type": "ui.click", "target": "Canva", "name": "Evaluate",
                              "expect_label": {"automation_id": "results", "name": "Display is 12"}})
    assert result["ok"] is True
    assert result["verification"]["method"] == "uia_expected_label_transition"


@pytest.mark.parametrize("mode", ["missing", "duplicate", "already", "mixed"])
def test_invalid_label_transition_blocks_before_input(mode):
    button, label = Control("Evaluate"), Control("Display is 0")
    label.AutomationId = "results"
    controls = [button, label]
    if mode == "missing": label.AutomationId = "different"
    if mode == "duplicate": controls.append(label)
    if mode == "already": label.Name = "Display is 12"
    runtime, _ = setup(controls)
    with pytest.raises(ValueError):
        runtime.activate("Canva", "Evaluate", expect_label={"automation_id": "results", "name": "Display is 12"},
                         expect_visible="Done" if mode == "mixed" else "")
    assert button.clicks == 0


def test_disappearing_label_after_input_is_uncertain():
    button, label = Control("Evaluate"), Control("Display is 0")
    label.AutomationId = "results"
    runtime, window = setup([button, label])
    button.Click = lambda **kwargs: window.children.remove(label)
    result = runtime.activate("Canva", "Evaluate", expect_label={"automation_id": "results", "name": "Display is 12"})
    assert result["ok"] is False
    assert result["input_sent"] is True
    assert result["verification"]["error_type"] == "UNCERTAIN_EFFECT"


def test_truncated_tree_cannot_prove_unique_control():
    runtime, _ = setup([Control("Save")])
    runtime.node_limit = 1
    with pytest.raises(ValueError, match="truncated"):
        runtime.execute({"type": "ui.fill", "target": "Canva", "name": "Save", "text": "x"})


def test_unnamed_nodes_obey_depth_bound():
    root = Control("")
    root.children = [root]
    runtime, _ = setup([root])
    nodes, _ = runtime.controls(root)
    assert nodes == []


def test_activation_requires_semantic_effect(monkeypatch):
    from nexora_os import visible_controls
    menu = Control("File")
    menu.ControlTypeName = "MenuItemControl"
    runtime, _ = setup([menu])
    clock = iter([0, 0, 5])
    monkeypatch.setattr(visible_controls.time, "monotonic", lambda: next(clock))
    # Isolate the observation scan's own timing; a click alone supplies no proof.
    runtime.controls = lambda window: ([menu], False)
    monkeypatch.setattr(visible_controls.time, "sleep", lambda seconds: None)
    result = runtime.activate("Canva", "File")
    assert menu.clicks == 1
    assert not result["ok"] and result["input_sent"]


def test_menu_activation_verifies_new_menu_items():
    menu = Control("File")
    menu.ControlTypeName = "MenuItemControl"
    runtime, window = setup([menu])
    opened = Control("Save as")
    opened.ControlTypeName = "MenuItemControl"
    menu.Click = lambda **kwargs: window.children.append(opened)
    assert runtime.activate("Canva", "File")["verification"]["method"] == "uia_new_menu_items"


def bound_runtime():
    menu = Control("File")
    menu.ControlTypeName = "MenuItemControl"
    menu.BoundingRectangle = SimpleNamespace(left=10, top=10, right=50, bottom=40)
    runtime, window = setup([menu])
    window.NativeWindowHandle = 123
    window.ProcessId = 7
    runtime.auto.ControlFromHandle = lambda handle: window
    runtime.auto.GetForegroundControl = lambda: window
    return runtime, window, menu


def test_bound_activation_rejects_changed_process_before_input():
    runtime, _, menu = bound_runtime()
    with pytest.raises(ValueError, match="process changed"):
        runtime.activate("Canva", "File", native_handle=123, process_id=8)
    assert menu.clicks == 0


def test_bound_activation_rejects_moved_target_before_input():
    runtime, _, menu = bound_runtime()
    with pytest.raises(ValueError, match="moved"):
        runtime.activate("Canva", "File", native_handle=123, process_id=7,
                         observed_bounds={"left": 20, "top": 10, "right": 60, "bottom": 40})
    assert menu.clicks == 0


def test_focus_loss_during_scan_is_rechecked_before_input():
    runtime, window, menu = bound_runtime()
    calls = []
    def foreground():
        calls.append(1)
        return window if len(calls) == 1 else SimpleNamespace(NativeWindowHandle=999)
    runtime.auto.GetForegroundControl = foreground
    with pytest.raises(ValueError, match="during inspection"):
        runtime.activate("Canva", "File", native_handle=123, process_id=7)
    assert menu.clicks == 0


def test_bound_activation_with_stable_target_requires_actual_postcondition():
    runtime, window, menu = bound_runtime()
    menu.Click = lambda **kwargs: window.children.append(Control("Export dialog"))
    result = runtime.activate("Canva", "File", native_handle=123, process_id=7, expect_visible="Export dialog",
                              observed_bounds={"left": 10, "top": 10, "right": 50, "bottom": 40})
    assert result["verification"]["verified"] is True
