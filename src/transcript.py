"""The schema of transcript.yaml, the file that drives the images, the voice and the video."""
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, StringConstraints, model_validator

from utils.fs import read_yaml

Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
# A plain file name, so a transcript cannot write outside its output folder.
FileName = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9][A-Za-z0-9 _.-]*$")]
Tone = Literal["curious", "thoughtful", "excited"]


class Reference(BaseModel):
    title: str
    url: str


class Claim(BaseModel):
    claim: str
    reference: Reference
    supported: bool | None = None
    score: float | None = None


class Part(BaseModel):
    model_config = ConfigDict(extra="forbid")  # a misspelled field is an error

    part: Text
    component: Text
    text: Text
    reasoning: Text | None = None
    tone: Tone | None = None
    question: Text | None = None
    requirements: Text | None = None
    diagram: str | None = None
    image: FileName
    audio: FileName
    accuracy_score: float | None = None
    claims: list[Claim] | None = None

    @model_validator(mode="after")
    def check_reasoning(self):
        """Every decision is spoken with its reasoning."""
        if (self.requirements or self.diagram) and not self.reasoning:
            raise ValueError(f"'{self.part}' has no reasoning")
        if self.reasoning and self.reasoning not in self.text:
            raise ValueError(f"The reasoning of '{self.part}' must also be in its text, word for word")
        return self


class Transcript(BaseModel):
    transcript: list[Part]

    @model_validator(mode="after")
    def check_order(self):
        first = [
            next((i for i, part in enumerate(self.transcript) if getattr(part, field)), None)
            for field in ("question", "requirements", "diagram")
        ]
        if first != [0, 1, 2]:
            raise ValueError("The parts must start with the question, then the requirements, then the design")
        return self


def load_parts(path):
    return read_yaml(path, Transcript).transcript
