"""What the page asks when somebody speaks instead of typing, or listens instead of reading."""

from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route

from .api import Refused, body, route
from .own.speech import LARGEST, CantHear, Microphone, Speech
from .own.voice import AROUND, LONGEST, LOUDEST, CantSpeak, Speaker, Voice
from .settings import Settings


class SpeechApi:
    def __init__(
        self, speech: Speech, microphone: Microphone, voice: Voice, speaker: Speaker, settings: Settings
    ) -> None:
        self.speech = speech
        self.microphone = microphone
        self.voice = voice
        self.speaker = speaker
        self.settings = settings

    def routes(self) -> list[Route]:
        return [
            route("/speech", self.words, "POST"),
            route("/speech", self.remove, "DELETE", here=True),
            route("/speech/fetch", self.fetch, "POST", here=True),
            route("/microphone", self.record, "POST", here=True),
            route("/microphone", self.level, here=True),
            route("/voice", self.sound, "POST"),
            route("/voice", self.remove_voice, "DELETE", here=True),
            route("/voice/fetch", self.fetch_voice, "POST", here=True),
            route("/speaker", self.play, "POST", here=True),
            route("/speaker", self.stop, "DELETE", here=True),
        ]

    async def words(self, request: Request) -> Response:
        """The words of a recording."""
        recording = await _content(request, LARGEST)
        try:
            return JSONResponse({"text": await self.speech.words(recording, self.settings["speech"])})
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

    # --- reading aloud

    async def sound(self, request: Request) -> Response:
        """A few sentences as sound. Nothing comes back when there is nothing in them to say."""
        said = await body(request)
        text, around = said.get("text"), said.get("around", "")
        if not isinstance(text, str) or not isinstance(around, str):
            raise Refused("not_understood")
        if len(text) > LONGEST:
            raise Refused("too_big", 413)
        small = said.get("small") is True

        async def wanted() -> bool:
            return not await request.is_disconnected()

        try:
            sound = await self.voice.sound(
                text, around[:AROUND], self.settings.language, self.settings["voice"], small, wanted
            )
        except CantSpeak as problem:
            raise Refused(problem.code) from problem
        if not sound:
            return Response(status_code=204)
        return Response(sound, media_type="application/octet-stream" if small else "audio/wav")

    async def fetch_voice(self, _: Request) -> Response:
        self.voice.fetch()
        return JSONResponse({}, 202)

    async def remove_voice(self, _: Request) -> Response:
        await self.voice.remove()
        return JSONResponse({})

    async def play(self, request: Request) -> Response:
        """Through the loudspeakers of this computer. Answers when it is over."""
        try:
            await self.speaker.play(await _content(request, LOUDEST))
        except CantSpeak as problem:
            raise Refused(problem.code) from problem
        return JSONResponse({})

    async def stop(self, _: Request) -> Response:
        await self.speaker.stop()
        return JSONResponse({})


async def _content(request: Request, most: int) -> bytes:
    content = bytearray()
    async for part in request.stream():
        content += part
        if len(content) > most:
            raise Refused("too_big", 413)
    return bytes(content)
