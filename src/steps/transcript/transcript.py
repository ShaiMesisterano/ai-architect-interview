from steps.diagram.diagram import read_diagram
from steps.transcript.schema import Rewrite, WrittenTranscript
from transcript import Part, Transcript
from utils.llm import ask, render_prompt
from utils.fs import to_yaml


def escape(text):
    """Make text safe inside a quoted Mermaid box."""
    return text.replace("#", "").replace('"', "'").replace("<", "#lt;").replace(">", "#gt;")


def format_box(id, title, items=()):
    return f'{id}["' + "<br/>".join([f"<b>{escape(title)}</b>", *map(escape, items)]) + '"]'


def check_claims(parts, sources):
    urls = {source.url for source in sources}
    for part in parts:
        for claim in part.claims:
            if claim.reference.url not in urls:
                raise ValueError(f"'{part.part}' cites a page that is not in the sources: {claim.reference.url}")


def split_diagram(diagram, ids):
    """Each component's own Mermaid lines: its box, then its arrows to components already shown."""
    components, arrows = read_diagram(diagram)
    if sorted(ids) != sorted(components):
        raise ValueError(f"Use every component exactly once: {', '.join(components)}")
    shown, result = set(), []
    for id in ids:
        shown.add(id)
        lines = [line for start, end, line in arrows if id in (start, end) and {start, end} <= shown]
        if len(shown) > 1 and not any(id in (start, end) and start != end and {start, end} <= shown for start, end, _ in arrows):
            raise ValueError(f"Component {id} has no arrow to a component already explained. Change the order")
        name, box = components[id]
        result.append((name, "\n".join([box, *lines])))
    return result


def build_parts(answer, diagram):
    """Turn the model's answer into the parts of transcript.yaml."""
    requirements = answer.requirements
    rows = [
        ("Understanding", "Question", answer.understanding, {"question": format_box("Q", answer.understanding.title)}),
        ("Requirements", "Requirements", requirements, {"requirements": "\n".join([
            format_box("FR", "Functional requirements", requirements.functional),
            format_box("NFR", "Non-functional requirements", requirements.non_functional),
        ])}),
    ]
    designs = split_diagram(diagram, [component.id for component in answer.components])
    for i, (component, (name, lines)) in enumerate(zip(answer.components, designs), 1):
        rows.append((f"Part {i}", name, component, {"diagram": lines}))
    rows.append(("Summary", "Complete design", answer.summary, {}))

    return Transcript(transcript=[
        Part(
            part=name, component=component, text=written.text, reasoning=getattr(written, "reasoning", None),
            tone=written.tone, **drawing, image=f"diagram{i}.png", audio=f"{name}.mp3",
            claims=[claim.model_dump() for claim in written.claims],
        )
        for i, (name, component, written, drawing) in enumerate(rows, 1)
    ]).transcript


def generate_transcript(topic, research, sources, diagram):
    def validate(answer, _):
        parts = build_parts(answer, diagram)
        check_claims(parts, sources)
        return parts

    prompt = render_prompt(
        "transcript/transcript.md.j2", topic=topic, research=to_yaml(research),
        sources=to_yaml([source.model_dump() for source in sources]), diagram=diagram,
    )
    return ask("Transcript", prompt, WrittenTranscript, validate)


def rewrite_parts(topic, research, sources, parts, failed):
    """Rewrite the failed parts. `failed` maps a part's name to the reviewer's comments."""
    def validate(answer, _):
        rewritten = {part.part: part for part in answer.parts}
        if set(rewritten) != set(failed):
            raise ValueError(f"Rewrite exactly these parts: {', '.join(failed)}")
        result = []
        for part in parts:
            if new := rewritten.get(part.part):
                part = Part.model_validate({
                    **part.model_dump(), "text": new.text, "reasoning": (new.reasoning or None) if part.reasoning else None,
                    "claims": [claim.model_dump() for claim in new.claims],
                })
            result.append(part)
        check_claims(result, sources)
        return result

    prompt = render_prompt(
        "transcript/rewrite.md.j2", topic=topic, research=to_yaml(research),
        sources=to_yaml([source.model_dump() for source in sources]),
        transcript=to_yaml([{"part": part.part, "text": part.text} for part in parts]),
        failed=to_yaml([{
            "part": part.part, "text": part.text,
            "claims": [claim.model_dump(include={"claim", "reference"}) for claim in part.claims],
            "problems": [problem.model_dump(exclude={"part"}) for problem in failed[part.part]],
        } for part in parts if part.part in failed]),
    )
    return ask("Rewrite", prompt, Rewrite, validate)
