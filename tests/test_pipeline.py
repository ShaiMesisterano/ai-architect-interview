"""Tests that need no keys: a local stand-in answers in place of OpenAI and ElevenLabs.

Run: uv run -m unittest discover tests
"""
import json
import os
import subprocess
import sys
import tempfile
import threading
import unittest
from decimal import Decimal
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest import mock

import yaml
from pydantic_ai import RunUsage

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), os.pardir)
sys.path.insert(0, os.path.join(ROOT, "src"))

SOURCE = "https://example.com/redis"
DIAGRAM = """flowchart LR
A[Client]
B[API Gateway]
C[Write Service]
D[Read Service]
E[(URL Database)]
F[(Redis Cache)]
A -->|HTTPS| B
B -->|create| C
B -->|open| D
C -->|insert| E
D -->|lookup| F
D -->|cache miss| E"""


def make_claim(url=SOURCE):
    return {"claim": "Redis keeps data in memory.", "reference": {"title": "Redis", "url": url}}


def make_transcript(order="ABCEDF", url=SOURCE):
    reason = "I choose this because users need it."
    components = [{
        "id": id, "text": ("For the high level design, the client opens links. " if i == 0 else f"This is component {id}. ") + reason,
        "reasoning": reason, "tone": "thoughtful", "claims": [make_claim(url)] if id == "F" else [],
    } for i, id in enumerate(order)]
    return {
        "understanding": {"title": "Design a \"tiny\" <URL> service", "text": "My understanding of the question is that links must be short.", "tone": "curious", "claims": []},
        "requirements": {
            "functional": ["Create a link", "Open a link", "See clicks"], "non_functional": ["Under 200 ms", "< 1% errors & retries", "Many reads"],
            "text": "I am going to list the functional and non-functional requirements. " + reason, "reasoning": reason, "tone": "thoughtful", "claims": [],
        },
        "components": components,
        "summary": {"text": "To summarize, it works.", "tone": "excited", "claims": []},
    }


def as_text(answer):
    return {"type": "message", "id": "msg_1", "role": "assistant", "status": "completed",
            "content": [{"type": "output_text", "text": answer if isinstance(answer, str) else json.dumps(answer), "annotations": []}]}


class Stub(BaseHTTPRequestHandler):
    """Answers like OpenAI's API. Tests change `answers`; each list gives one answer per call, the last one repeats."""
    answers, calls = {}, []

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if self.path.startswith("/v1/text-to-speech/"):
            Stub.calls.append(("voice", body))
            self.reply(b"mp3", "audio/mpeg")
            return
        fields = set(body["text"]["format"]["schema"]["properties"])
        kind = {"result": "research", "mermaid": "diagram"}.get(next(iter(fields)))
        if kind is None:
            kind = "transcript" if "summary" in fields else "review" if body.get("tools") else "rewrite"
        Stub.calls.append((kind, body))
        queue = Stub.answers[kind]
        answer = queue.pop(0) if len(queue) > 1 else queue[0]
        if callable(answer):
            answer = answer(body)
        if isinstance(answer, int):
            self.send_response(answer)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        if not isinstance(answer, tuple):
            answer = ([as_text(answer)], "completed")
        output, status = answer
        self.reply(json.dumps({
            "id": f"resp_{len(Stub.calls)}", "object": "response", "created_at": 1, "model": body["model"], "output": output,
            "status": status, "incomplete_details": {"reason": "max_output_tokens"} if status == "incomplete" else None,
            "parallel_tool_calls": True, "tool_choice": "auto", "tools": [], "usage": {
                "input_tokens": 1, "output_tokens": 1, "total_tokens": 2,
                "input_tokens_details": {"cached_tokens": 0}, "output_tokens_details": {"reasoning_tokens": 0}},
        }).encode(), "application/json")

    def reply(self, data, content_type):
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):
        pass


server = ThreadingHTTPServer(("127.0.0.1", 0), Stub)
threading.Thread(target=server.serve_forever, daemon=True).start()
URL = f"http://127.0.0.1:{server.server_port}"
os.environ.update(
    OPENAI_BASE_URL=URL + "/v1", ELEVENLABS_API_URL=URL, OPENAI_API_KEY="test", ELEVENLABS_API_KEY="test",
    ENVIRONMENT="DEV", ELEVENLABS_MODEL="", MODEL_NAME="",
)

import generate_speech
import main
from errors import PipelineError
from steps.diagram.diagram import check_diagram
from steps.transcript.schema import WrittenTranscript
from steps.transcript.transcript import build_parts
from render_diagram import generate_diagrams
from transcript import Transcript, load_parts
from utils import llm
from utils.fs import save_yaml


def web(url=SOURCE, ok=True, action="open_page"):
    """The model opening one page, or only finding it in a search."""
    return [{
        "type": "web_search_call", "id": f"ws_{action}", "status": "completed" if ok else "failed",
        "action": {"type": "open_page", "url": url} if action == "open_page" else {"type": "search", "queries": ["redis"]},
        "results": [{"type": "text_result", "url": url, "title": "Redis", "snippet": "Page"}] if ok else None,
    }]


REFUSAL = as_text("") | {"content": [{"type": "refusal", "refusal": "No"}]}


def get_prompt(body):
    content = body["input"][0]["content"]
    return content if isinstance(content, str) else content[0]["text"]


def research(url=SOURCE):
    return as_text({"result": {"kind": "Research", "data": {
        "understanding": "Links must be short.", "functional_requirements": ["Create", "Open", "Count"],
        "non_functional_requirements": ["Fast", "Available", "Many reads"], "approach": "Start simple.",
        "core_entities": ["Link"], "api": ["POST /links"], "data_flow": [],
        "facts": [{"technology": "Redis", "fact": "It keeps data in memory.", "url": url}],
    }}})


def review(score, verdict="supported", ok=True):
    """Review whichever parts were sent, giving every claim this score."""
    def answer(body):
        parts = yaml.safe_load(get_prompt(body).split("<parts>\n")[1].split("</parts>")[0])
        return web(ok=ok) + [as_text({"parts": [{
            "part": part["part"], "unlisted_claims": [], "reasoning_score": 0.9, "reasoning_comment": "Good",
            "claims": [{"number": claim["number"], "verdict": verdict, "score": score, "reason": "Checked"} for claim in part["claims"]],
        } for part in parts]})], "completed"
    return answer


REWRITE = {"parts": [{
    "part": "Part 6", "text": "The cache is fast. I use it because reads are frequent.",
    "reasoning": "I use it because reads are frequent.", "claims": [make_claim()],
}]}


class PipelineTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = folder.name
        self.transcript_path = os.path.join(self.path, "transcript.yaml")
        Stub.calls = []
        Stub.answers = {
            "research": [(web() + [research()], "completed")], "diagram": [{"mermaid": DIAGRAM}],
            "transcript": [make_transcript()], "review": [review(0.9)], "rewrite": [REWRITE],
        }
        usage = mock.patch.object(llm, "usage", RunUsage())
        usage.start()
        self.addCleanup(usage.stop)

    def write(self):
        main.write_transcript("Design a URL shortener", self.path, self.transcript_path)
        return {part.part: part for part in load_parts(self.transcript_path)}

    def count(self, kind):
        return [name for name, _ in Stub.calls].count(kind)

    def test_accurate_first_time(self):
        parts = self.write()
        self.assertEqual(parts["Part 6"].accuracy_score, 0.9)
        self.assertEqual(parts["Part 6"].diagram, "F[(Redis Cache)]\nD -->|lookup| F")
        self.assertEqual(parts["Part 5"].diagram, "D[Read Service]\nB -->|open| D\nD -->|cache miss| E")
        self.assertEqual(self.count("rewrite"), 0)
        generate_diagrams(self.transcript_path, self.path)
        self.assertTrue(os.path.exists(os.path.join(self.path, "diagram9.png")))

    def test_only_failed_part_is_rewritten(self):
        Stub.answers["review"] = [review(0.5), review(0.95)]
        parts = self.write()
        self.assertEqual((self.count("rewrite"), self.count("review")), (1, 2))
        self.assertEqual(parts["Part 6"].text, REWRITE["parts"][0]["text"])
        self.assertEqual(parts["Part 6"].accuracy_score, 0.9)  # the reasoning score is now the lowest
        self.assertTrue(parts["Part 1"].text.startswith("For the high level design"))

    def test_fails_after_three_retries(self):
        Stub.answers["review"] = [review(0.7), review(0.75), review(0.6)]
        with self.assertRaises(PipelineError) as caught:
            self.write()
        error = caught.exception.response
        self.assertEqual((error.code, error.part, error.attempts, error.best_score), ("INSUFFICIENT_ACCURACY", "Part 6", 4, 0.75))
        self.assertEqual((self.count("rewrite"), self.count("review")), (3, 4))
        self.assertFalse(os.path.exists(self.transcript_path))

    def test_error_file_and_no_video(self):
        Stub.answers["review"] = [review(0.1)]
        with mock.patch.object(main, "OUTPUT_PATH", self.path), mock.patch.object(sys, "argv", ["main.py", "Design X"]):
            self.assertEqual(main.main(), 1)
        self.assertEqual(sorted(os.listdir(os.path.join(self.path, "design_x"))), ["diagram.yaml", "error.yaml", "research.yaml"])

    def fail(self):
        with self.assertRaises(PipelineError) as caught:
            self.write()
        return caught.exception.response

    def test_page_that_cannot_be_opened_fails_the_claim(self):
        Stub.answers["review"] = [review(0.9, ok=False)]
        self.assertEqual(self.fail().failed_claims[0].reason, "The page could not be opened.")

    def test_unknown_verdict_does_not_pass(self):
        Stub.answers["review"] = [review(1.0, verdict="unknown")]
        self.assertEqual(self.fail().code, "INSUFFICIENT_ACCURACY")

    def test_every_failure_is_a_structured_error(self):
        not_a_question = as_text({"result": {"kind": "NotADesignQuestion", "data": {"reason": "This is a cake recipe."}}})
        cases = [
            ("research", ([not_a_question], "completed"), "INVALID_QUESTION", 1),
            ("research", (web() + [research(url="https://made-up.com")], "completed"), "INVALID_RESPONSE", 3),
            ("diagram", {"wrong": "schema"}, "INVALID_RESPONSE", 3),
            ("diagram", ([as_text('{"mermaid": "flow')], "incomplete"), "INVALID_RESPONSE", 1),
            ("diagram", ([REFUSAL], "completed"), "REFUSED", 1),
            ("diagram", 401, "API_ERROR", 1),
        ]
        for kind, answer, code, calls in cases:
            with self.subTest(code=code, kind=kind):
                self.setUp()
                Stub.answers[kind] = [answer]
                error = self.fail()
                self.assertEqual((error.status, error.code, self.count(kind)), ("error", code, calls))
                self.assertTrue(error.step and error.message)

    def test_temporary_api_failure_is_retried(self):
        Stub.answers["diagram"] = [503, {"mermaid": DIAGRAM}]
        self.write()
        self.assertEqual(self.count("diagram"), 2)

    def test_cost_limit_covers_the_whole_run(self):
        llm.usage.cost = Decimal("0.60")
        self.assertEqual(self.fail().code, "BUDGET_EXCEEDED")

    def test_finished_steps_are_not_paid_for_again(self):
        self.write()
        self.write()
        self.assertEqual((self.count("research"), self.count("diagram")), (1, 1))

    def test_a_search_result_is_not_an_opened_page(self):
        Stub.answers["research"] = [(web(action="search") + [research()], "completed"), (web() + [research()], "completed")]
        self.write()
        self.assertEqual(self.count("research"), 2)
        first, second = [body for kind, body in Stub.calls if kind == "research"]
        self.assertEqual(first["max_tool_calls"], 13)
        self.assertIn("pages you did not open", json.dumps(second["input"][-1]))
        self.assertIn("Page", json.dumps(second["input"]))  # the retry still sees what was found

    def test_invalid_answers_are_retried_with_the_reason(self):
        Stub.answers["diagram"] = [{"mermaid": DIAGRAM.replace("F[(Redis", "F{(Redis")}, {"mermaid": DIAGRAM}]
        Stub.answers["transcript"] = [make_transcript(order="AFBCED"), make_transcript(url="https://made-up.com"), make_transcript()]
        self.write()
        prompts = [json.dumps(body["input"][-1]) for kind, body in Stub.calls if kind == "transcript"]
        self.assertIn("no arrow to a component already explained", prompts[1])
        self.assertIn("not in the sources", prompts[2])
        self.assertEqual(self.count("diagram"), 2)

    def test_interview_rules_are_in_every_writing_prompt(self):
        Stub.answers["review"] = [review(0.5), review(0.9)]
        self.write()
        for kind in ("research", "diagram", "transcript", "rewrite"):
            prompt = next(json.dumps(body["input"][0]) for name, body in Stub.calls if name == kind)
            self.assertIn("Do not look for the answer to this question.", prompt, kind)


    def test_evaluation_runs_the_same_steps_without_the_blocked_sites(self):
        solve = subprocess.run([sys.executable, os.path.join(ROOT, "eval", "solve.py")], input="Design a URL shortener",
                               capture_output=True, text=True)
        self.assertEqual(solve.returncode, 0, solve.stderr)
        self.assertEqual(json.loads(solve.stdout)["mermaid"], DIAGRAM)
        self.assertEqual([kind for kind, _ in Stub.calls], ["research", "diagram"])
        for tool in Stub.calls[0][1]["tools"]:
            self.assertIn("github.com", tool["filters"]["blocked_domains"])

    def test_evaluation_rejects_an_answer_that_used_a_blocked_site(self):
        url = "https://raw.githubusercontent.com/someone/answers"
        Stub.answers["research"] = [(web(url) + [research(url)], "completed")]
        solve = subprocess.run([sys.executable, os.path.join(ROOT, "eval", "solve.py")], input="Design a URL shortener",
                               capture_output=True, text=True)
        self.assertEqual((solve.returncode, solve.stdout), (1, ""))
        self.assertIn("opened a blocked site", solve.stderr)


class ChecksTest(unittest.TestCase):
    def parts(self):
        return build_parts(WrittenTranscript.model_validate(make_transcript()), DIAGRAM)

    def test_diagram_problems(self):
        for text, message in [
            (DIAGRAM.replace("flowchart LR", "graph TD"), "first line"),
            (DIAGRAM + "\nX -->|a| A", "no component"),
            (DIAGRAM + "\nG[Lonely]", "Not connected"),
            ("flowchart LR\nA[One]\nB[Two]\nA -->|x| B", "6 to 9"),
        ]:
            with self.subTest(message), self.assertRaisesRegex(ValueError, message):
                check_diagram(text)

    def test_transcript_problems(self):
        for index, field, value, message in [
            (0, "question", None, "must start with the question"), (3, "reasoning", "Not in the text", "must also be in its text"),
            (3, "reasoning", None, "has no reasoning"), (4, "audio", "", "audio"), (4, "audio", "../x.mp3", "audio"), (4, "image", "/tmp/x.png", "image"), (4, "reasonning", "x", "reasonning"),
        ]:
            parts = [part.model_dump() for part in self.parts()]
            parts[index][field] = value
            with self.subTest(message), self.assertRaisesRegex(ValueError, message):
                Transcript.model_validate({"transcript": parts})

    def test_elevenlabs_markup(self):
        with tempfile.TemporaryDirectory() as path, mock.patch.object(generate_speech, "ENVIRONMENT", "PROD"):
            Stub.calls = []
            yaml_path = os.path.join(path, "transcript.yaml")
            save_yaml(yaml_path, Transcript(transcript=self.parts()))
            generate_speech.generate_speech(yaml_path, path)
        texts = [body["text"] for _, body in Stub.calls]
        self.assertEqual(Stub.calls[0][1]["model_id"], "eleven_v4")
        self.assertEqual(texts[0], "[curious] My understanding of the question is that links must be short. [long pause]")
        self.assertEqual(texts[3], "[thoughtful] This is component B. [pause] [thoughtful] I choose this because users need it.")
        self.assertEqual(texts[-1], "[long pause] [excited] To summarize, it works.")


if __name__ == "__main__":
    unittest.main()
