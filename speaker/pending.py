"""A 202 response that keeps the work item open for a later retry."""

from dataclasses import dataclass, field


@dataclass(frozen=True)
class Pending:
    body: dict = field(default_factory=dict)
    status: int = 202
