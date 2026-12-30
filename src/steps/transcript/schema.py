"""What the model returns when it writes or rewrites the transcript."""
from pydantic import BaseModel, Field

from transcript import Reference, Text, Tone


class WrittenClaim(BaseModel):
    claim: Text
    reference: Reference = Field(description="Copied exactly from the sources")


class Understanding(BaseModel):
    title: Text = Field(description="The question in at most 6 words")
    text: Text
    tone: Tone
    claims: list[WrittenClaim]


class Requirements(BaseModel):
    functional: list[Text] = Field(min_length=3, max_length=3, description="3 items of at most 6 words")
    non_functional: list[Text] = Field(min_length=3, max_length=3, description="3 items of at most 6 words")
    text: Text
    reasoning: Text = Field(description="The reasoning sentence, copied word for word from the text")
    tone: Tone
    claims: list[WrittenClaim]


class Component(BaseModel):
    id: Text = Field(description="The component's one-letter id in the diagram")
    text: Text
    reasoning: Text = Field(description="The reasoning sentence, copied word for word from the text")
    tone: Tone
    claims: list[WrittenClaim]


class Summary(BaseModel):
    text: Text
    tone: Tone
    claims: list[WrittenClaim]


class WrittenTranscript(BaseModel):
    understanding: Understanding
    requirements: Requirements
    components: list[Component]
    summary: Summary


class RewrittenPart(BaseModel):
    part: Text = Field(description="The part's name, unchanged")
    text: Text
    reasoning: str = Field(description="Copied word for word from the text. Empty if the part had none")
    claims: list[WrittenClaim]


class Rewrite(BaseModel):
    parts: list[RewrittenPart]
