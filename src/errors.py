"""Every failure ends in the same structured answer, saved as error.yaml."""
from typing import Literal

from pydantic import BaseModel

Code = Literal[
    "INVALID_QUESTION",  # the question does not ask for a system design
    "INVALID_RESPONSE",  # The answer was still invalid after the retries
    "INSUFFICIENT_ACCURACY",  # a part stayed below the required accuracy
    "REFUSED",  # The model declined to answer
    "BUDGET_EXCEEDED",  # the run reached its cost or request limit
    "API_ERROR",  # The model could not be reached, or rejected the request
]


class FailedClaim(BaseModel):
    part: str
    claim: str
    url: str = ""
    reason: str


class ErrorResponse(BaseModel):
    status: Literal["error"] = "error"
    code: Code
    message: str
    step: str | None = None
    part: str | None = None
    required_score: float | None = None
    best_score: float | None = None
    attempts: int | None = None
    failed_claims: list[FailedClaim] | None = None


class PipelineError(Exception):
    def __init__(self, code, message, **details):
        super().__init__(message)
        self.response = ErrorResponse(code=code, message=message, **details)
