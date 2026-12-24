"""What the page asks when somebody speaks instead of typing."""

from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route

from .api import Refused, body, route
from .own.speech import LARGEST, CantHear, Microphone, Speech
from .settings import Settings


class SpeechApi:
    def __init__(self, speech: Speech, microphone: Microphone, settings: Settings) -> None:
        self.speech = speech
        self.microphone = microphone
        self.settings = settings

    def routes(self) -> list[Route]:
        return [
            route("/speech", self.words, "POST"),
            route("/speech", self.remove, "DELETE", here=True),
            route("/speech/fetch", self.fetch, "POST", here=True),
            route("/microphone", self.record, "POST", here=True),
            route("/microphone", self.level, here=True),
        ]

    async def words(self, request: Request) -> Response:
        """The words of a recording."""
        recording = bytearray()
        async for part in request.stream():
            recording += part
            if len(recording) > LARGEST:
                raise Refused("too_big", 413)
        try:
            return JSONResponse({"text": await self.speech.words(bytes(recording), self.settings["speech"])})
        except CantHear as problem:
            raise Refused(problem.code) from problem

    async def fetch(self, _: Request) -> Response:
        self.speech.fetch()
        return JSONResponse({}, 202)

    async def remove(self, _: Request) -> Response:
        await self.speech.remove()
        return JSONResponse({})

    async def level(self, _: Request) -> Response:
        return JSONResponse({"level": round(self.microphone.level(), 4)})

    async def record(self, request: Request) -> Response:
        """Opens the microphone of this computer, or closes it and gives back what it heard."""
        try:
            if (await body(request)).get("on") is True:
                await self.microphone.start()
                return JSONResponse({})
            return Response(await self.microphone.stop(), media_type="audio/wav")
        except CantHear as problem:
            raise Refused(problem.code) from problem
