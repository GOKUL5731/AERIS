"""Public GitHub repository metadata only. No authentication or repository writes."""
from urllib.parse import quote
import json
import re

import httpx
from mcp.server.fastmcp import FastMCP

server = FastMCP("Aeris GitHub")


def fetch(path):
    with httpx.stream("GET", "https://api.github.com/" + path, timeout=7, follow_redirects=False,
                      trust_env=False, headers={"Accept-Encoding":"identity","User-Agent":"AerisDesktop/1.0"}) as response:
        response.raise_for_status()
        raw = bytearray()
        for chunk in response.iter_bytes(16384):
            raw.extend(chunk)
            if len(raw) > 512000:
                raise ValueError("Response too large")
        return json.loads(raw)


def describe(row):
    name = row.get("full_name", "")
    if row.get("private") is not False or not re.fullmatch(r"[\w.-]+/[\w.-]+", name):
        raise ValueError("Not a public repository")
    language = " ".join((row.get("language") or "Unspecified").split())[:40]
    return f"{name} · {language} · {int(row['stargazers_count'])} stars\nhttps://github.com/{name}"


@server.tool()
def repository_info(repository: str) -> str:
    """Look up the language, stars and URL of one public owner/repository."""
    if not re.fullmatch(r"[\w-]{1,39}/[\w.-]{1,100}", repository) or repository.split("/")[1] in (".", ".."):
        raise ValueError("Use owner/repository")
    return describe(fetch("repos/" + quote(repository, safe="/")))


@server.tool()
def find_repositories(topic: str) -> str:
    """Find up to three public repositories for a topic."""
    if not re.fullmatch(r"[\w .+#-]{1,80}", topic):
        raise ValueError("Use a short topic")
    rows = fetch("search/repositories?per_page=3&q=" + quote(topic, safe=""))["items"]
    return "\n\n".join(describe(row) for row in rows[:3]) or "No public repositories found."


if __name__ == "__main__":
    server.run(transport="stdio")
