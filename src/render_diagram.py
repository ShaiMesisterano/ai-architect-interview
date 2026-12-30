"""Create one 1280x720 PNG per part of a transcript YAML.

The complete diagram is laid out once. Each part's image leaves out what has not been
introduced yet, so every box stays in the same position in all images.

From top to bottom: the `question` line, the `requirements` lines, then the `diagram` lines.
"""
import io
import os
import re
import textwrap

import mermaidx
from PIL import Image

from transcript import load_parts
from utils.logger import log_info

FRAME_SIZE = (1280, 720)
MARGIN = 40
# How Mermaid's SVG names boxes (id) and arrows with their labels (data-id).
ELEMENT = re.compile(r' (id="my-svg-flowchart-[^"]+"|data-id="L_[^"]+")')
MAX_SCALE = 2.0  # keeps small diagrams from being blown up
# Larger text and tighter gaps, so labels stay readable at 1280x720.
MERMAID_CONFIG = {
    "themeVariables": {"fontSize": "24px"},
    "flowchart": {"rankSpacing": 25, "nodeSpacing": 45, "padding": 12, "wrappingWidth": 700},
}


def wrap_name(line):
    """Break a long component name over two lines: B[Load Balancer] -> B[Load<br/>Balancer]"""
    match = re.fullmatch(r"(\w+[\[(]+)([^\[\]()]+)([\])]+)", line.strip())
    if not match:
        return line
    return match[1] + "<br/>".join(textwrap.wrap(match[2], 12)) + match[3]


def build_design(lines):
    """The design on its own, used to check that a new diagram can be drawn."""
    return "\n".join(["flowchart LR", *map(wrap_name, lines)])


def build_source(question, requirements, design):
    ids = [re.match(r"\w+", line.strip())[0] for line in requirements]
    side_by_side = " ~~~ ".join(ids)  # invisible link
    question_id = re.match(r"\w+", question.strip())[0]
    lines = ["flowchart TB", question, "classDef list fill:#f5f7ff"]
    if requirements:
        lines += ["subgraph requirements [ ]", "direction LR", *requirements, side_by_side, "end"]
        lines += [f"{question_id} ~~~ requirements", "style requirements fill:none,stroke:none"]
        lines += [f"class {','.join(ids)} list"]
    if design:
        lines += ["subgraph design [ ]", "direction LR", *map(wrap_name, design), "end"]
        lines += ["requirements ~~~ design", "style design fill:none,stroke:none"]
    return "\n".join(lines)


def build_sources(parts):
    """Mermaid text for each part: its own lines plus those of all earlier parts."""
    sources, question, requirements, design = [], "", [], []
    for part in parts:
        question = part.question or question
        requirements += (part.requirements or "").splitlines()
        design += (part.diagram or "").splitlines()
        sources.append(build_source(question, requirements, design))
    return sources


def get_svg(part, source):
    """Lay out one part's Mermaid text, naming the part if the text is invalid."""
    try:
        return mermaidx.render(source, config=MERMAID_CONFIG).svg()
    except Exception as e:
        raise RuntimeError(f"Could not render '{part.part}': {e}\n\nMermaid text:\n{source}") from e


def get_elements(svg):
    return set(ELEMENT.findall(svg))


def show_only(svg, visible):
    """The same SVG with every box, arrow and label that is not in `visible` hidden."""
    return ELEMENT.sub(lambda match: match[0] if match[1] in visible else match[0] + ' display="none"', svg)


def to_image(svg, width=None):
    png = mermaidx.svg_to_png(svg, width=width, background="#ffffff")
    return Image.open(io.BytesIO(png)).convert("RGB")


def get_width(svg):
    """Largest width at which the diagram fits the frame."""
    width, height = to_image(svg).size
    scale = min(MAX_SCALE, (FRAME_SIZE[0] - 2 * MARGIN) / width, (FRAME_SIZE[1] - 2 * MARGIN) / height)
    return round(width * scale)


def generate_diagrams(yaml_path, output_dir):
    parts = load_parts(yaml_path)
    svgs = [get_svg(part, source) for part, source in zip(parts, build_sources(parts))]
    os.makedirs(output_dir, exist_ok=True)

    complete = svgs[-1]
    all_elements = get_elements(complete)
    width = get_width(complete)
    for part, svg in zip(parts, svgs):
        visible = get_elements(svg)
        if not visible <= all_elements:
            raise RuntimeError(f"'{part.part}' has elements missing from the complete diagram: {visible - all_elements}")
        image = to_image(show_only(complete, visible), width)
        frame = Image.new("RGB", FRAME_SIZE, "white")
        frame.paste(image, ((FRAME_SIZE[0] - image.width) // 2, (FRAME_SIZE[1] - image.height) // 2))
        path = os.path.join(output_dir, part.image)
        frame.save(path)
        log_info(f"   {part.image}: {part.component}")

