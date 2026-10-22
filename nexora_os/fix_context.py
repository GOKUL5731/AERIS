"""Patch AERISContext.tsx to add aeris.state.changed handler."""
import re

filepath = r"frontend\src\context\AERISContext.tsx"

with open(filepath, "r", encoding="utf-8") as f:
    content = f.read()

# Find the brain.state.changed block and prepend aeris.state.changed handler
old_block = '  if (topic === "brain.state.changed") {'
new_block = """  if (topic === "aeris.state.changed" && payload && typeof payload === "object") {
    const ns = String((payload as Record<string, unknown>).new_state ?? "");
    if (ns) return ns as GCoreState;
  }
  if (topic === "brain.state.changed") {"""

if old_block in content:
    content = content.replace(old_block, new_block, 1)
    with open(filepath, "w", encoding="utf-8") as f:
        f.write(content)
    print("OK - aeris.state.changed handler added")
else:
    print("ERROR - target block not found")

# Also add RECALLING and DEGRADED to GCoreState type if missing
if '"RECALLING"' not in content:
    content = content.replace(
        '  | "UNDERSTANDING"',
        '  | "UNDERSTANDING"\n  | "RECALLING"'
    )
    
if '"DEGRADED"' not in content:
    content = content.replace(
        '  | "ERROR"',
        '  | "DEGRADED"\n  | "ERROR"'
    )
    
if '"RECALLING"' in content or '"DEGRADED"' in content:
    with open(filepath, "w", encoding="utf-8") as f:
        f.write(content)
    print("OK - added RECALLING and DEGRADED states")
