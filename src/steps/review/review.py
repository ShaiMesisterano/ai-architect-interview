from typing import Literal

from pydantic import BaseModel, Field

from config import MAX_ATTEMPTS, REQUIRED_ACCURACY
from errors import FailedClaim, PipelineError
from steps.transcript.transcript import rewrite_parts
from utils.llm import ask, render_prompt
from utils.fs import to_yaml
from utils.logger import log_info


class ClaimReview(BaseModel):
    number: int
    verdict: Literal["supported", "not_supported", "unknown"]
    score: float = Field(ge=0, le=1)
    reason: str


class PartReview(BaseModel):
    part: str
    claims: list[ClaimReview]
    unlisted_claims: list[str]
    reasoning_score: float = Field(ge=0, le=1)
    reasoning_comment: str


class Review(BaseModel):
    parts: list[PartReview]


def review_parts(topic, parts):
    """A separate model call opens every reference and judges the parts. Returns the reviews and the opened URLs."""
    def validate(answer, pages):
        reviews = {review.part: review for review in answer.parts}
        if sorted(review.part for review in answer.parts) != sorted(part.part for part in parts):
            raise ValueError(f"Review each of these parts exactly once: {', '.join(part.part for part in parts)}")
        for part in parts:
            if sorted(claim.number for claim in reviews[part.part].claims) != list(range(1, len(part.claims) + 1)):
                raise ValueError(f"'{part.part}' has {len(part.claims)} claims. Review each one exactly once, by its number")
        return reviews, set(pages)

    content = to_yaml([{
        "part": part.part,
        "text": part.text,
        "reasoning": part.reasoning or "",
        "claims": [{"number": i, "claim": claim.claim, "url": claim.reference.url} for i, claim in enumerate(part.claims, 1)],
    } for part in parts])
    urls = {claim.reference.url for part in parts for claim in part.claims}
    # Opening a page and looking for text in it are two calls. A few are spare.
    return ask("Review", render_prompt("review/review.md.j2", topic=topic, parts=content), Review, validate, web_calls=2 * len(urls) + 3)


def score_part(part, review, opened):
    """Add the scores to the part. Its accuracy is its weakest score, so one wrong claim cannot hide."""
    results = {result.number: result for result in review.claims}
    scores, problems, claims = [], [], []

    def add(score, claim, reason, url=""):
        scores.append(score)
        if score < REQUIRED_ACCURACY:
            problems.append(FailedClaim(part=part.part, claim=claim, url=url, reason=reason))

    for i, claim in enumerate(part.claims, 1):
        result, url = results[i], claim.reference.url
        supported = result.verdict == "supported" and url in opened
        score = result.score if supported else 0.0
        claims.append(claim.model_copy(update={"supported": supported, "score": score}))
        add(score, claim.claim, result.reason if url in opened else "The page could not be opened.", url)
    for claim in review.unlisted_claims:
        add(0.0, claim, "The claim has no reference.")
    if part.reasoning:
        add(review.reasoning_score, part.reasoning, review.reasoning_comment)
    return part.model_copy(update={"claims": claims, "accuracy_score": min(scores, default=1.0)}), problems


def ensure_accuracy(topic, research, sources, parts):
    """Review every part. Rewrite and review again the ones below the required accuracy, or fail."""
    pending = [part.part for part in parts]
    best = {}
    for attempt in range(1, MAX_ATTEMPTS + 1):
        reviews, opened = review_parts(topic, [part for part in parts if part.part in pending])
        failed = {}
        for i, part in enumerate(parts):
            if part.part in pending:
                parts[i], problems = score_part(part, reviews[part.part], opened)
                best[part.part] = max(best.get(part.part, 0.0), parts[i].accuracy_score)
                log_info(f"   {part.part}: accuracy {parts[i].accuracy_score:.2f}")
                if problems:
                    failed[part.part] = problems
        if not failed:
            return parts
        if attempt < MAX_ATTEMPTS:
            log_info(f"   Rewriting {', '.join(failed)} (retry {attempt} of {MAX_ATTEMPTS - 1})")
            parts = rewrite_parts(topic, research, sources, parts, failed)
            pending = list(failed)

    name = next(iter(failed))
    raise PipelineError(
        "INSUFFICIENT_ACCURACY", f"Could not reach the required accuracy for {', '.join(failed)}.", step="Review",
        part=name, required_score=REQUIRED_ACCURACY, best_score=best[name], attempts=MAX_ATTEMPTS,
        failed_claims=[problem for problems in failed.values() for problem in problems],
    )
