"""What the page can ask about connectors, and the answers of the person to what wants to happen there."""

import html
from typing import Any

from starlette.requests import Request
from starlette.responses import HTMLResponse, JSONResponse, Response
from starlette.routing import Route

from .actions import Actions
from .api import Refused, body, maybe, only_here, route, words, yes_no_or_nothing
from .connectors import CantConnect, Connectors
from .replies import Replies
from .settings import Settings

LONGEST_ADDRESS = 2000
MOST_ACTIVITY = 60

PAGE = """<!doctype html><html lang="{language}" dir="{way}"><meta charset="utf-8">
<meta name="viewport" content="width=device-width">
<meta name="color-scheme" content="light dark"><title>L-Ai</title>
<style>body{{font:17px/1.5 system-ui,sans-serif;display:grid;place-items:center;
min-height:90vh;margin:0;padding:0 24px}}
main{{max-width:26rem}}h1{{font-size:1.4rem;font-weight:600;margin:0 0 .4rem}}p{{margin:0;opacity:.75}}</style>
<main><h1>{title}</h1><p>{text}</p></main></html>"""
WHY_NOT = ("declined", "sign_in_away", "sign_in_inside", "too_late")


class ConnectorsApi:
    def __init__(self, connectors: Connectors, actions: Actions, replies: Replies, settings: Settings) -> None:
        self.connectors = connectors
        self.actions = actions
        self.replies = replies
        self.settings = settings

    def routes(self) -> list[Route]:
        return [
            route("/connectors", self.add, "POST", here=True),
            route("/connectors/{id}", self.get),
            route("/connectors/{id}", self.change, "PATCH"),
            route("/connectors/{id}", self.remove, "DELETE"),
            route("/connectors/{id}/look", self.look, "POST"),
            route("/connectors/{id}/fetch", self.fetch, "POST", here=True),
            route("/reminders/{id:int}", self.seen, "POST"),
            route("/reminders/{id:int}", self.drop, "DELETE"),
            route("/connectors/{id}/tools", self.confirm, "PUT", here=True),
            route("/connectors/{id}/sign-in", self.sign_in, "POST", here=True),
            route("/connectors/{id}/sign-out", self.sign_out, "POST"),
            route("/actions/{id}", self.decide, "POST"),
            route("/activity", self.activity),
            # The browser comes back here after a sign-in, from the page of somebody else.
            Route("/callback", self.signed_in),
            Route("/callback/{which}", self.signed_in),
        ]

    async def add(self, request: Request) -> Response:
        values = await body(request)
        found = await self.connectors.add(
            words(values, "address", LONGEST_ADDRESS),
            words(values, "name"),
            maybe(values, "client_id"),
            _secret(values, "secret"),
            _secret(values, "token"),
        )
        return JSONResponse({"connector": found}, 201)

    async def get(self, request: Request) -> Response:
        return JSONResponse({"connector": self.connectors.get(request.path_params["id"])})

    async def change(self, request: Request) -> Response:
        values = await body(request)
        if values.keys() & {"token", "folder", "link"}:
            only_here(request)
        await self.connectors.change(request.path_params["id"], values)
        return JSONResponse({})

    async def remove(self, request: Request) -> Response:
        await self.connectors.remove(request.path_params["id"])
        return JSONResponse({})

    async def look(self, request: Request) -> Response:
        """Asks the server for its tools again."""
        id = request.path_params["id"]
        await self.connectors.look(id)
        return JSONResponse({"connector": self.connectors.get(id)})

    async def fetch(self, request: Request) -> Response:
        """Downloads what one of L-Ai's own tools needs, after a click."""
        self.connectors.fetch(request.path_params["id"])
        return JSONResponse({}, 202)

    async def seen(self, request: Request) -> Response:
        """The person read a reminder. With `later` it comes once more in a while."""
        later = yes_no_or_nothing(await body(request), "later")
        if self.connectors.own:
            self.connectors.own.reminders.seen(request.path_params["id"], bool(later))
        return JSONResponse({})

    async def drop(self, request: Request) -> Response:
        if self.connectors.own:
            self.connectors.own.reminders.drop(request.path_params["id"])
        return JSONResponse({})

    async def confirm(self, request: Request) -> Response:
        values = await body(request)
        tools = values.get("tools")
        if not isinstance(tools, dict):
            raise Refused("not_understood")
        id = request.path_params["id"]
        self.connectors.confirm(id, tools, yes_no_or_nothing(values, "local_only"))
        return JSONResponse({"connector": self.connectors.get(id)})

    async def sign_in(self, request: Request) -> Response:
        values = await body(request)
        address = await self.connectors.sign_in(
            request.path_params["id"], maybe(values, "client_id"), _secret(values, "secret")
        )
        return JSONResponse({"address": address})

    async def sign_out(self, request: Request) -> Response:
        await self.connectors.sign_out(request.path_params["id"])
        return JSONResponse({})

    async def signed_in(self, request: Request) -> Response:
        """A page for the browser, not for the app. It repeats nothing of what came in the address."""
        try:
            name = await self.connectors.signed_in(str(request.url))
        except CantConnect as problem:
            why = f"callback.{problem.code if problem.code in WHY_NOT else 'why'}"
            return self._page("callback.failed", why, status=400)
        return self._page("callback.done", "callback.close", name=html.escape(name))

    def _page(self, title: str, text: str, status: int = 200, **values: str) -> Response:
        say, language = self.settings.say, self.settings.language
        way = "rtl" if language == "ar" else "ltr"
        page = PAGE.format(language=language, way=way, title=say(title, **values), text=say(text))
        return HTMLResponse(page, status)

    async def decide(self, request: Request) -> Response:
        """Yes or no to what stands on a card. The values aren't part of it: they are in the database already."""
        yes = (await body(request)).get("yes")
        if not isinstance(yes, bool):
            raise Refused("not_understood")
        return JSONResponse({"state": await self.replies.decide(request.path_params["id"], yes)})

    async def activity(self, request: Request) -> Response:
        try:
            before = float(request.query_params["before"]) if "before" in request.query_params else None
        except ValueError as error:
            raise Refused("not_understood") from error
        found = self.actions.activity(before, MOST_ACTIVITY + 1)
        return JSONResponse({"activity": found[:MOST_ACTIVITY], "more": len(found) > MOST_ACTIVITY})


def _secret(values: dict[str, Any], name: str) -> str | None:
    """Tokens can be long."""
    if not values.get(name):
        return None
    return words(values, name, 20_000).strip()
