import re

import mermaidx
from pydantic import BaseModel, Field

from render_diagram import build_design
from utils.llm import ask, render_prompt
from utils.fs import to_yaml

NAME = r"[A-Za-z0-9 ]+"
COMPONENT = re.compile(rf"([A-Z])(?:\[({NAME})\]|\[\(({NAME})\)\]|\[\[({NAME})\]\])")
ARROW = re.compile(r"([A-Z]) -->\|[^|\[\](){}\"]+\| ([A-Z])")


class Diagram(BaseModel):
    mermaid: str = Field(description="The complete Mermaid text, with no code fences")


def read_diagram(text):
    """Split Mermaid text into components {id: (name, line)} and arrows [(from, to, line)]."""
    lines = [line.strip().rstrip(";") for line in text.splitlines() if line.strip()]
    if not lines or lines[0] != "flowchart LR":
        raise ValueError('The first line must be "flowchart LR"')
    components, arrows = {}, []
    for line in lines[1:]:
        if match := COMPONENT.fullmatch(line):
            if match[1] in components:
                raise ValueError(f"The id {match[1]} is used twice")
            components[match[1]] = ((match[2] or match[3] or match[4]).strip(), line)
        elif match := ARROW.fullmatch(line):
            arrows.append((match[1], match[2], line))
        else:
            raise ValueError(f"This line is not a component or an arrow in the required form: {line}")
    return components, arrows


def check_diagram(text):
    components, arrows = read_diagram(text)
    if not 6 <= len(components) <= 9:
        raise ValueError(f"The diagram has {len(components)} components, it needs 6 to 9")
    for start, end, line in arrows:
        if start not in components or end not in components:
            raise ValueError(f"This arrow uses an id that has no component: {line}")
    connected = {next(iter(components))}
    for _ in components:
        connected |= {id for start, end, _ in arrows if {start, end} & connected for id in (start, end)}
    if connected != set(components):
        raise ValueError(f"Not connected to the rest: {', '.join(sorted(set(components) - connected))}")
    try:
        mermaidx.render(build_design([line for _, line in components.values()] + [line for *_, line in arrows])).svg()
    except Exception as e:
        raise ValueError(f"Mermaid could not draw the diagram: {e}") from e


def generate_diagram(topic, research):
    def validate(answer, _):
        check_diagram(answer.mermaid)
        return Diagram(mermaid=answer.mermaid.strip())

    return ask("Diagram", render_prompt("diagram/diagram.md.j2", topic=topic, research=to_yaml(research)), Diagram, validate)
