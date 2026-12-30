from pydantic import BaseModel, Field

from errors import PipelineError
from transcript import Reference, Text
from utils.llm import ask, render_prompt

MAX_WEB_CALLS = 13  # about 5 searches and 8 pages


class Fact(BaseModel):
    technology: str
    fact: str
    url: str = Field(description="The exact URL of a page you opened")


class Research(BaseModel):
    understanding: Text
    functional_requirements: list[Text] = Field(min_length=3, max_length=3)
    non_functional_requirements: list[Text] = Field(min_length=3, max_length=5)
    approach: Text
    core_entities: list[Text] = Field(min_length=1)
    api: list[Text] = Field(min_length=1)
    data_flow: list[Text]
    facts: list[Fact] = Field(min_length=1)


class NotADesignQuestion(BaseModel):
    """Use this when the question does not ask for the design of a software system."""
    reason: Text


class ResearchResult(BaseModel):
    research: Research
    sources: list[Reference]


def generate_research(topic):
    """Research the question on the web. The sources are the pages the model really opened."""
    def validate(answer, pages):
        if isinstance(answer, NotADesignQuestion):
            return answer
        not_opened = {fact.url for fact in answer.facts} - set(pages)
        if not_opened:
            raise ValueError(f"These facts cite pages you did not open: {', '.join(sorted(not_opened))}")
        return ResearchResult(research=answer, sources=[Reference(title=title, url=url) for url, title in pages.items()])

    prompt = render_prompt("research/research.md.j2", topic=topic)
    result = ask("Research", prompt, [Research, NotADesignQuestion], validate, web_calls=MAX_WEB_CALLS)
    if isinstance(result, NotADesignQuestion):
        raise PipelineError("INVALID_QUESTION", result.reason, step="Research")
    return result
