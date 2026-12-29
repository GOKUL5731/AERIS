"""Small, deterministic circuit experiments for teaching."""

import math
import re

PRESETS = {
    "simulate a bell pair": (
        "h0 cx01",
        "H puts q0 in superposition. Controlled X correlates q1 with q0. The measured bits agree.",
    ),
    "simulate superposition": ("h0", "A Hadamard gate gives equal probability to 0 and 1."),
    "simulate a ghz state": (
        "h0 cx01 cx12",
        "Two controlled X gates spread the correlation to all three qubits.",
    ),
    "demonstrate interference": (
        "h0 z0 h0",
        "Z changes the relative phase. A second Hadamard converts it to a definite 1.",
    ),
}


def simulate(command):
    circuit, note = PRESETS.get(command, (command.removeprefix("simulate circuit "), ""))
    gates = circuit.strip().split()
    if not 1 <= len(gates) <= 16 or not all(re.fullmatch(r"(?:[hxz][012]|cx[012][012])", g) for g in gates):
        raise ValueError("Try Simulate circuit H0 CX01. Use H, X, Z and CX on qubits 0 to 2.")
    n = 1 + max(int(c) for c in circuit if c.isdigit())
    order = [1 << (n - i - 1) for i in range(n)]
    state = [1.0] + [0.0] * (2**n - 1)
    wires = [f"q{i} |0⟩ " for i in range(n)]
    for gate in gates:
        target = int(gate[-1])
        control = int(gate[-2]) if gate.startswith("cx") else None
        if target == control:
            raise ValueError("Control and target must differ.")
        for i in range(n):
            symbol = gate[0].upper() if control is None else "X"
            wires[i] += "─" + (symbol if i == target else "●" if i == control else "─") + "─"
        for i in range(len(state)):
            if i & order[target] or control is not None and not i & order[control]:
                continue
            j = i | order[target]
            a, b = state[i], state[j]
            if gate.startswith("h"):
                state[i], state[j] = (a + b) / math.sqrt(2), (a - b) / math.sqrt(2)
            elif gate.startswith("z"):
                state[j] = -b
            else:
                state[i], state[j] = b, a
    if not math.isclose(sum(x * x for x in state), 1):
        raise ArithmeticError("Invalid state")
    rows = [f"|{i:0{n}b}⟩  {a * a:.2%}  ·  amplitude {a:+.4f}" for i, a in enumerate(state) if abs(a) > 1e-10]
    return "\n".join(["Local circuit simulation · q0 on the left", *wires, *rows, note]).strip()
