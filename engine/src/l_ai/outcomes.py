"""How the call of a tool ended, for whoever calls one.

`link.py` and `signing.py` need the MCP library, which is large: from a slow disk it takes seconds. Most tools that come
with L-Ai don't need it, so what they say about their end stands here.
"""

import asyncio
import importlib
from dataclasses import dataclass
from typing import TYPE_CHECKING, Literal

if TYPE_CHECKING:
    from mcp.client.oauth import Challenge

Code = Literal[
    "unreachable",
    "not_there",  # something answers, but it isn't a connector
    "slow",
    "broken",
    "sign_in",  # needs a sign-in
    "sign_in_ended",  # had one, and it is over
    "more_access",  # the sign-in doesn't allow this
    "sign_in_away",  # the place where one signs in doesn't answer
    "said_error",  # it answered with an error, which doesn't say whether something was changed
]


class LinkProblem(Exception):
    def __init__(self, code: Code, detail: str = "", challenge: "Challenge | None" = None) -> None:
        super().__init__(f"{code}: {detail}" if detail else code)
        self.code: Code = code
        self.detail = detail[:500]
        self.challenge = challenge


@dataclass(frozen=True)
class Outcome:
    """How a call ended. `unsure` means that it may have happened all the same."""

    state: Literal["done", "refused", "unsure", "not_sent"]
    text: str = ""
    problem: LinkProblem | None = None
    pictures: tuple[bytes, ...] = ()  # PNG or JPEG, already made safe


async def loaded(module: str = f"{__package__}.link") -> None:
    """Called before the first import of a module that needs the library. In a thread, so that everything else goes on.
    Who comes second waits too: a module that is only half there would stop them at their own import."""
    await asyncio.to_thread(importlib.import_module, module)
