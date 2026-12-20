"""Scheduled messages, for the page."""

from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route

from .api import Refused, body, route, words
from .scheduled import AHEAD, CantSchedule, Scheduled


class ScheduledApi:
    def __init__(self, scheduled: Scheduled) -> None:
        self.scheduled = scheduled

    def routes(self) -> list[Route]:
        return [
            route("/scheduled", self.add, "POST"),
            route("/scheduled/preview", self.preview, "POST"),
            route("/scheduled/{id}", self.change, "PATCH"),
            route("/scheduled/{id}", self.remove, "DELETE"),
            route("/scheduled/{id}/send", self.send, "POST"),
        ]

    async def add(self, request: Request) -> Response:
        return JSONResponse({"id": self._save(await body(request))}, 201)

    async def change(self, request: Request) -> Response:
        self._save(await body(request), request.path_params["id"])
        return JSONResponse({})

    def _save(self, values: dict[str, object], id: str | None = None) -> str:
        try:
            return self.scheduled.save(values, id)
        except CantSchedule as error:
            raise Refused("not_understood") from error

    async def remove(self, request: Request) -> Response:
        self.scheduled.remove(request.path_params["id"])
        return JSONResponse({})

    async def send(self, request: Request) -> Response:
        return JSONResponse({"chat": await self.scheduled.send_now(request.path_params["id"])})

    async def preview(self, request: Request) -> Response:
        values = await body(request)
        ahead = values.get("ahead", 0)
        if ahead not in AHEAD:
            raise Refused("not_understood")
        return JSONResponse(self.scheduled.preview(words(values, "connector"), ahead))
