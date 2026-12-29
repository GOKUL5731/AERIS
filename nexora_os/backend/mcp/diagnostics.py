"""Read-only stdio plugin, launched in a separate isolated Python process."""
from mcp.server.fastmcp import FastMCP
import psutil

server = FastMCP("Aeris Diagnostics")


@server.tool()
def memory_status() -> str:
    """Return current local RAM use without process names or file information."""
    ram = psutil.virtual_memory()
    return f"RAM {ram.percent}% used, {ram.available / 2**30:.1f} GiB available."


@server.tool()
def cpu_status() -> str:
    """Measure total CPU load over one second without listing processes."""
    return f"CPU {psutil.cpu_percent(interval=1):.1f}% used."


@server.tool()
def disk_status() -> str:
    """Return free space on the Aeris installation volume without listing files."""
    from pathlib import Path
    usage = psutil.disk_usage(Path(__file__).anchor)
    return f"Storage {usage.free / 2**30:.1f} GiB free, {usage.percent}% used."


if __name__ == "__main__":
    server.run(transport="stdio")

