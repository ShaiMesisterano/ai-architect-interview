"""Runs the agent's own research and diagram steps on the question from standard input, and prints JSON.

These are the steps that make the architecture. The words, the voice and the video do not change it.
"""
import json
import os
import sys
from urllib.parse import urlsplit

result = sys.stdout
sys.stdout = sys.stderr  # the agent logs to standard output
# The simulator and its reference answers are on GitHub. Whole domains are blocked, so no mirror is missed.
os.environ["BLOCKED_SITES"] = "github.com,githubusercontent.com,github.io,jsdelivr.net"
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), os.pardir, "src"))

from config import BLOCKED_SITES  # noqa: E402
from errors import PipelineError  # noqa: E402
from steps.diagram.diagram import generate_diagram  # noqa: E402
from steps.research.research import generate_research  # noqa: E402
from utils.llm import check_key, usage  # noqa: E402
from utils.fs import to_yaml  # noqa: E402


def main():
    question = sys.stdin.read().strip()
    check_key()
    research = generate_research(question)
    hosts = [urlsplit(source.url).hostname or "" for source in research.sources]
    if leaks := [host for host in hosts if any(host == site or host.endswith("." + site) for site in BLOCKED_SITES)]:
        raise RuntimeError(f"The agent opened a blocked site, so this answer does not count: {', '.join(leaks)}")
    diagram = generate_diagram(question, research.research)
    json.dump({
        "mermaid": diagram.mermaid,
        "cost": float(usage.cost or 0),
        "tokens": {"prompt": usage.input_tokens, "completion": usage.output_tokens, "total": usage.total_tokens},
        "research": research.model_dump(),
    }, result)


if __name__ == "__main__":
    try:
        main()
    except PipelineError as e:
        sys.exit(to_yaml(e.response))
    except Exception as e:
        sys.exit(f"Error: {e}")
