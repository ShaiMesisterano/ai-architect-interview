"""Evaluate the agent with Promptfoo and the SystemDesign Simulator.

uv run eval/evaluate.py setup                       install everything (once)
uv run eval/evaluate.py check                       test the evaluation itself, no key needed
uv run eval/evaluate.py run                         ask the agent five questions and score the answers
uv run eval/evaluate.py run url-shortener netflix   ask the questions you choose
uv run eval/evaluate.py list                        show all questions
uv run eval/evaluate.py view                        open the last report in a browser
"""
import argparse
import glob
import json
import os
import re
import shutil
import subprocess
import sys
import webbrowser
from datetime import datetime

EVAL = os.path.dirname(os.path.abspath(__file__))
CACHE = os.path.join(EVAL, ".cache")
SIMULATOR = os.path.join(CACHE, "simulator")
SIMULATOR_URL = "https://github.com/saakshigupta2002/system-design.git"
SIMULATOR_COMMIT = "0c211c7d2666cee8fefef2f4f7dc303a41e850c7"
NODE_VERSION = (22, 22)
# One of each kind: many reads, live messages, background work, money, large files.
QUESTIONS = ["url-shortener", "chat-system", "web-crawler", "payment-system", "video-streaming"]


def call(*command, **options):
    return subprocess.run(command, cwd=EVAL, check=True, **options)


def setup():
    version = shutil.which("node") and subprocess.run(["node", "--version"], capture_output=True, text=True).stdout
    if not version or tuple(map(int, version.strip("v\n").split(".")[:2])) < NODE_VERSION:
        raise RuntimeError(f"Install Node.js {'.'.join(map(str, NODE_VERSION))} or newer")
    call("npm", "ci", "--no-audit", "--no-fund")
    if not os.path.isdir(SIMULATOR):
        call("git", "init", "--quiet", SIMULATOR)
    call("git", "-C", SIMULATOR, "fetch", "--quiet", "--depth", "1", SIMULATOR_URL, SIMULATOR_COMMIT)
    call("git", "-C", SIMULATOR, "checkout", "--quiet", "--force", SIMULATOR_COMMIT)
    call("npx", "esbuild", "simulator.ts", "--bundle", "--platform=node", "--format=esm", "--log-level=warning",
         f"--alias:@={SIMULATOR}/src", f"--outfile={CACHE}/simulator.mjs")
    print("Ready.")


def promptfoo(*arguments, **variables):
    """Promptfoo runs without internet: it sends usage data even when told not to. Only the agent goes online."""
    env = os.environ | variables | {
        "PROMPTFOO_CONFIG_DIR": os.path.join(CACHE, "promptfoo"),
        "PROMPTFOO_DISABLE_TELEMETRY": "1", "PROMPTFOO_DISABLE_UPDATE": "1", "PROMPTFOO_DISABLE_REMOTE_GENERATION": "1",
        "AGENT_PROXY": os.environ.get("https_proxy", ""), "https_proxy": "http://127.0.0.1:9",
    }
    return subprocess.run(["npx", "promptfoo", *arguments], cwd=EVAL, env=env)


def evaluate(provider, questions):
    path = os.path.join(EVAL, "results", f"{datetime.now():%Y-%m-%d_%H-%M-%S}_{provider}.json")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    promptfoo("eval", "--no-cache", "--no-table", "--no-progress-bar", "--no-share", "--max-concurrency", "5",
              "--filter-providers", f"^{provider}$", "--output", path, path.replace(".json", ".html"), EVAL_QUESTIONS=",".join(questions), LOG_LEVEL="error")
    if not os.path.exists(path):
        raise RuntimeError("Promptfoo stopped before it wrote the results")
    with open(path, encoding="utf-8") as file:
        results = json.load(file)["results"]["results"]
    if len(results) != len(questions):
        raise RuntimeError(f"Promptfoo ran {len(results)} of {len(questions)} questions")
    for result in results:
        report(result)
    scored = [r for r in results if get_evaluation(r)]
    average = f", average {sum(get_evaluation(r)['score'] for r in scored) / len(scored):.0f}/100" if scored else ""
    print(f"\n{sum(r['success'] for r in results)} of {len(results)} passed{average}, ${sum(r.get('cost') or 0 for r in results):.3f} for tokens")
    print(f"Everything is in {os.path.relpath(path)}")
    return 0 if all(r["success"] for r in results) else 1


def get_evaluation(result):
    parts = (result.get("gradingResult") or {}).get("componentResults") or []
    return next((p["metadata"]["evaluation"] for p in parts if (p.get("metadata") or {}).get("evaluation")), None)


def report(result):
    print(f"\n{'PASS' if result['success'] else 'FAIL'}  {result['testCase']['description']}")
    e = get_evaluation(result)
    if not e:
        print(f"  No score: {result.get('error') or 'unknown error'}")
        return
    print(f"  Score        {e['score']}/100 ({e['verdict']}), needs {e['passScore']}")
    print(f"  Compare      the simulator's website gives {e['original']}, and {e['referenceScore']} to its own answer")
    print("  Categories   " + ", ".join(f"{c['category']} {c['score']}/{c['maxScore']}" for c in e["categories"]))
    print("  Bottlenecks  " + (", ".join(f"{b['component']} (needs {b['copiesNeeded']} copies)" for b in e["bottlenecks"]) or "none"))
    failed = [
        f"{r['name']} {r['actual']:,} of {r['required']:,} {r['unit']}" + ("" if r["name"] in e["referenceMeets"] else " (its own answer fails too)")
        for r in e["requirements"] if not r["met"]
    ]
    print("  Failed       " + (", ".join(failed) or "none"))
    advice = {}
    for text in (text for c in e["categories"] for text in c["feedback"]):
        first = re.split(r"(?<=[a-z)])\. | — ", text)[0].rstrip(".")
        advice.setdefault(" ".join(first.lower().split()[:3]), first)
    for text in advice.values():
        print(f"  - {text}")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True, metavar="command")
    commands.add_parser("setup", help="install everything (once)")
    commands.add_parser("check", help="test the evaluation itself, no key needed")
    run = commands.add_parser("run", help="ask the agent and score its answers")
    run.add_argument("questions", nargs="*", default=QUESTIONS, help="question ids, see the list command")
    run.add_argument("--reference", action="store_true", help="score the simulator's own answers instead of the agent")
    commands.add_parser("list", help="show all questions")
    commands.add_parser("view", help="open the last report in a browser")
    args = parser.parse_args()

    if args.command == "setup":
        return setup()
    if not os.path.exists(os.path.join(CACHE, "simulator.mjs")):
        raise RuntimeError("Run setup first: uv run eval/evaluate.py setup")
    if args.command == "check":
        return subprocess.run(["npm", "test", "--silent"], cwd=EVAL).returncode
    if args.command == "view":
        reports = sorted(glob.glob(os.path.join(EVAL, "results", "*.html")))
        if not reports:
            raise RuntimeError("There is no report yet. Use the run command first")
        # A file, not Promptfoo's own web page: that one is open to the whole network and to other websites.
        print(reports[-1])
        webbrowser.open(f"file://{reports[-1]}")
        return 0
    script = 'import("./questions.mjs").then(({ QUESTIONS: q }) => console.log(q.map((p) => p.id + "|" + p.difficulty + "|" + p.title).join("\\n")))'
    known = [line.split("|") for line in call("node", "-e", script, capture_output=True, text=True).stdout.splitlines()]
    if args.command == "list":
        for id, difficulty, title in known:
            print(f"{id:24} {difficulty:8} {title}")
        return 0
    if unknown := set(args.questions) - {id for id, *_ in known}:
        raise ValueError(f"Unknown questions: {', '.join(sorted(unknown))}. See: uv run eval/evaluate.py list")
    return evaluate("reference" if args.reference else "agent", args.questions)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as e:
        sys.exit(f"Error: {e}")
