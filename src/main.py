"""Turn a system design interview question into a short narrated video.

uv run src/main.py "Design a URL shortener"
uv run src/main.py --transcript examples/url_shortener/transcript.yaml
"""
import argparse
import os
import re
import shutil
import sys

from config import ENVIRONMENT, OUTPUT_PATH
from errors import PipelineError
from generate_speech import check_voice, generate_speech
from generate_video import generate_video
from steps.diagram.diagram import Diagram, generate_diagram
from steps.research.research import ResearchResult, generate_research
from steps.review.review import ensure_accuracy
from steps.transcript.transcript import generate_transcript
from render_diagram import generate_diagrams
from transcript import Transcript, load_parts
from utils.llm import check_key, usage
from utils.fs import read_yaml, save_yaml, to_yaml
from utils.logger import log_error, log_info

MAX_QUESTION_LENGTH = 300


def write_transcript(topic, output_path, transcript_path):
    """Research, diagram, transcript and review. Finished steps are read from their files."""
    research_path = os.path.join(output_path, "research.yaml")
    diagram_path = os.path.join(output_path, "diagram.yaml")

    log_info("1. Research")
    if not os.path.exists(research_path):
        save_yaml(research_path, generate_research(topic))
    result = read_yaml(research_path, ResearchResult)
    research, sources = result.research, result.sources

    log_info("2. Diagram")
    if not os.path.exists(diagram_path):
        save_yaml(diagram_path, generate_diagram(topic, research))
    diagram = read_yaml(diagram_path, Diagram).mermaid

    log_info("3. Transcript")
    parts = generate_transcript(topic, research, sources, diagram)

    log_info("4. Review")
    parts = ensure_accuracy(topic, research, sources, parts)
    save_yaml(transcript_path, Transcript(transcript=parts))
    log_info(f"   AI: {usage.requests} requests, ${usage.cost or 0:.3f} for tokens")


def create_video(transcript_path, output_path):
    log_info("5. Images")
    generate_diagrams(transcript_path, output_path)
    log_info(f"6. Voice ({ENVIRONMENT})")
    generate_speech(transcript_path, output_path)
    log_info("7. Video")
    path = generate_video(transcript_path, output_path)
    log_info(f"Done: {path}")
    if ENVIRONMENT == "PROD":
        title = re.search(r"<b>(.*?)</b>", load_parts(transcript_path)[0].question)[1]
        log_info(f"Publish it with this title: {title} | Voice: elevenlabs.io")


def main():
    parser = argparse.ArgumentParser(description="Turn a system design question into a short video")
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("topic", nargs="?", help='for example "Design a URL shortener"')
    source.add_argument("--transcript", help="make the video from a transcript.yaml, without AI")
    args = parser.parse_args()

    check_voice()
    if args.transcript:
        load_parts(args.transcript)
        output_path = os.path.join(OUTPUT_PATH, os.path.basename(os.path.dirname(os.path.abspath(args.transcript))))
    else:
        if len(args.topic) > MAX_QUESTION_LENGTH:
            raise ValueError(f"The question is longer than {MAX_QUESTION_LENGTH} characters")
        name = re.sub(r"[^a-z0-9]+", "_", args.topic.lower()).strip("_")[:60]
        if not name:
            raise ValueError("The question needs some letters or numbers")
        output_path = os.path.join(OUTPUT_PATH, name)
        if not os.path.exists(os.path.join(output_path, "transcript.yaml")):
            check_key()  # stop early if the key is missing
    os.makedirs(output_path, exist_ok=True)

    transcript_path = os.path.join(output_path, "transcript.yaml")
    error_path = os.path.join(output_path, "error.yaml")
    if os.path.exists(error_path):
        os.remove(error_path)
    if args.transcript:
        if os.path.abspath(args.transcript) != transcript_path:
            shutil.copyfile(args.transcript, transcript_path)
    elif not os.path.exists(transcript_path):
        try:
            write_transcript(args.topic, output_path, transcript_path)
        except PipelineError as e:
            save_yaml(error_path, e.response)
            log_error(to_yaml(e.response))
            return 1
    create_video(transcript_path, output_path)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as e:
        log_error(f"Error: {e}")
        sys.exit(1)
