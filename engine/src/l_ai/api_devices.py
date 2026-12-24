"""What the page can ask about the person's other devices, and what those say when they are added."""

from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route

from .api import Refused, body, route, words
from .devices import MINUTES, CantLink, Devices, own_name


class DevicesApi:
    def __init__(self, devices: Devices) -> None:
        self.devices = devices

    def routes(self) -> list[Route]:
        return [
            route("/link", self.do, "POST", here=True),
            route("/link/join", self.join, "POST"),
            route("/link/leave", self.leave, "POST"),
            route("/link/{device}", self.remove, "DELETE", here=True),
        ]

    async def do(self, request: Request) -> Response:
        try:
            match await body(request):
                case {"do": "code"}:
                    return JSONResponse({"code": await self.devices.code(), "minutes": MINUTES})
                case {"do": "stop"}:
                    self.devices.stop_waiting()
                case {"do": "relay", "relay": str(relay)}:
                    self.devices.use_relay(relay)
                case _:
                    raise Refused("not_understood")
        except CantLink as problem:
            raise Refused(problem.code) from problem
        return JSONResponse({})

    async def join(self, request: Request) -> Response:
        """From a device that has a code. The guard let it come this far, and no further."""
        device = request.scope.get("device")
        if not device:
            raise Refused("not_understood")
        values = await body(request)
        try:
            self.devices.join(device, words(values, "code"), words(values, "name"))
        except CantLink as problem:
            raise Refused(problem.code, 403) from problem
        return JSONResponse({"name": own_name()})

    async def leave(self, request: Request) -> Response:
        if device := request.scope.get("device"):
            self.devices.remove(device)
        return JSONResponse({})

    async def remove(self, request: Request) -> Response:
        self.devices.remove(request.path_params["device"])
        return JSONResponse({})
