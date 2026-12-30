"""The only place that calls OpenAI. Every answer follows a schema, is validated, and is retried with the error."""
import os
from decimal import Decimal

import pydantic_ai
from jinja2 import Environment, FileSystemLoader, StrictUndefined
from pydantic_ai import Agent, ModelRetry, NativeOutput, RunContext, RunUsage, UsageLimits
from pydantic_ai import exceptions as ai_errors
from pydantic_ai.capabilities import NativeTool
from pydantic_ai.messages import NativeToolCallPart, NativeToolReturnPart
from pydantic_ai.models.openai import OpenAIResponsesModel, OpenAIResponsesModelSettings
from pydantic_ai.native_tools import WebSearchTool
from pydantic_ai.providers.openai import OpenAIProvider

from config import BLOCKED_SITES, MAX_COST, MODEL_NAME, OPENAI_API_KEY
from errors import PipelineError
from utils.logger import log_info

pydantic_ai.BANNER_ENABLED = False

SETTINGS = OpenAIResponsesModelSettings(
    max_tokens=32000,  # includes the tokens the model uses to think
    openai_include_web_search_results=True,  # gives the page titles, and lets a retry see the pages again
)
# A missing value in a prompt is an error, not a silent gap.
PROMPTS = Environment(
    loader=FileSystemLoader(os.path.join(os.path.dirname(__file__), os.pardir, "steps")),
    undefined=StrictUndefined,
)
usage = RunUsage()  # shared by all calls, so the limit covers the whole video


def render_prompt(template, **params):
    return PROMPTS.get_template(template).render(**params)


def check_key():
    if not OPENAI_API_KEY:
        raise RuntimeError("Add OPENAI_API_KEY to .env, or make a video from an example with --transcript")


def get_opened_pages(messages):
    """The pages the model really opened: {url: title}. A page that only appeared in search results does not count."""
    parts = [part for message in messages for part in message.parts]
    returns = {part.tool_call_id: part.content for part in parts if isinstance(part, NativeToolReturnPart)}
    results = [result for content in returns.values() for result in content.get("results", [])]
    titles = {result["url"]: result["title"] for result in results if result.get("url") and result.get("title")}
    pages = {}
    for part in parts:
        if isinstance(part, NativeToolCallPart) and returns.get(part.tool_call_id, {}).get("status") == "completed":
            action = part.args_as_dict()
            if action.get("type") == "open_page" and action.get("url"):
                pages[action["url"]] = titles.get(action["url"], action["url"])
    return pages


def ask(step, prompt, schema, validate, web_calls=0, retries=2):
    """Ask the model for an answer in one of the given schemas.

    `validate(answer, opened_pages)` returns the final result, or raises ValueError. The model then gets the
    error and tries again, up to `retries` times. `web_calls` limits searches and page visits together, for each
    try. Any failure becomes a PipelineError.
    """
    tools = [NativeTool(WebSearchTool(blocked_domains=BLOCKED_SITES or None))] if web_calls else []
    settings = SETTINGS | ({"extra_body": {"max_tool_calls": web_calls}} if web_calls else {})
    model = OpenAIResponsesModel(MODEL_NAME, provider=OpenAIProvider(api_key=OPENAI_API_KEY))
    agent = Agent(model, output_type=NativeOutput(schema), capabilities=tools, retries=retries, model_settings=settings)
    problems = []

    @agent.output_validator
    def check(context: RunContext, answer):
        try:
            return validate(answer, get_opened_pages(context.messages))
        except ValueError as e:
            problems.append(str(e))
            log_info(f"   Rejected: {e}")
            raise ModelRetry(str(e)) from e

    try:
        return agent.run_sync(prompt, usage=usage, usage_limits=UsageLimits(cost_limit=Decimal(MAX_COST))).output
    except ai_errors.UsageLimitExceeded as e:
        raise PipelineError("BUDGET_EXCEEDED", f"The run reached its limit: {e}", step=step) from e
    except ai_errors.ContentFilterError as e:
        raise PipelineError("REFUSED", "The model declined to answer.", step=step) from e
    except ai_errors.ModelAPIError as e:
        raise PipelineError("API_ERROR", str(e), step=step) from e
    except ai_errors.UnexpectedModelBehavior as e:
        raise PipelineError("INVALID_RESPONSE", f"{e}. {problems[-1] if problems else ''}".strip(), step=step) from e
