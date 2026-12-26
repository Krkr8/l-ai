"""The places models come from, and how to ask each of them what it has."""

import asyncio
import re
from dataclasses import dataclass
from typing import Any

import httpx2

from .models.anthropic import VERSION as ANTHROPIC_VERSION
from .models.base import ModelProblem, Thinking, client, complaint, connection_problem, is_this_computer

UNKNOWN_LIMIT = 128_000  # for clouds that don't say. A chat that turns out too long is corrected later.
ROOM = 16_384  # what we ask Ollama and LM Studio to hold
ROOM_TO_THINK = 25_000  # tokens, on top of those for the answer. So much is what OpenAI advises


@dataclass(frozen=True)
class Place:
    kind: str
    name: str
    address: str
    needs_key: bool = True
    keys: str = ""  # the page where a key is made
    billing: str = ""


PLACES = {
    place.kind: place
    for place in (
        Place("ollama", "Ollama", "http://127.0.0.1:11434", needs_key=False),
        Place("lmstudio", "LM Studio", "http://127.0.0.1:1234", needs_key=False),
        Place("address", "", "", needs_key=False),
        Place("anthropic", "Anthropic", "https://api.anthropic.com/v1",
              keys="https://platform.claude.com/settings/keys", billing="https://platform.claude.com/settings/billing"),
        Place("openai", "OpenAI", "https://api.openai.com/v1",
              keys="https://platform.openai.com/api-keys", billing="https://platform.openai.com/settings/organization/billing"),
        Place("google", "Google", "https://generativelanguage.googleapis.com/v1beta",
              keys="https://aistudio.google.com/apikey", billing="https://aistudio.google.com/usage"),
        Place("openrouter", "OpenRouter", "https://openrouter.ai/api/v1",
              keys="https://openrouter.ai/settings/keys", billing="https://openrouter.ai/settings/credits"),
        Place("deepseek", "DeepSeek", "https://api.deepseek.com/v1",
              keys="https://platform.deepseek.com/api_keys", billing="https://platform.deepseek.com/top_up"),
    )
}  # fmt: skip


def places() -> list[dict[str, Any]]:
    return [
        {"kind": one.kind, "name": one.name, "needs_key": one.needs_key, "keys": one.keys, "billing": one.billing}
        for one in PLACES.values()
    ]


# Models in OpenAI's list that can't chat.
NOT_FOR_CHATS = re.compile(
    r"embed|whisper|tts|dall-e|image|moderation|audio|realtime|transcribe|sora|babbage|davinci|instruct|rerank|"
    r"search-api|search-preview|computer-use|veo|imagen|aqa",
    re.IGNORECASE,
)


def model(name: str, label: str = "", limit: int = UNKNOWN_LIMIT, sees: bool = True, **more: Any) -> dict[str, Any]:
    return {"name": name, "label": label or name, "limit": limit, "sees": sees, **more}


def is_cloud(kind: str) -> bool:
    """These always leave the computer, also when their address looks near, as with a proxy."""
    return kind in PLACES and PLACES[kind].needs_key


# Models that think, by the beginnings of their names. OpenAI's list doesn't say it, and older settings of L-Ai don't.
THINK = {
    "openai": re.compile(r"o\d|gpt-(?:[5-9]|\d\d)(?!.*-chat)"),
    "google": re.compile(r"gemini-(?:2\.5|[3-9]|\d\d)"),
    "deepseek": re.compile(""),
}
EFFORTS = ("minimal", "low", "medium", "high", "xhigh", "max")


def thinks(kind: str, about: dict[str, Any]) -> bool:
    """Whether it can be chosen how much this model thinks."""
    if "thinks" in about:
        return bool(about["thinks"])
    return kind in THINK and THINK[kind].match(about["name"]) is not None


def thinking(kind: str, about: dict[str, Any]) -> Thinking:
    """How this model is told to think, and to answer quickly. Every cloud has its own words for that."""
    if not is_cloud(kind) or not thinks(kind, about):
        return Thinking(back=kind != "google")
    room = min(ROOM_TO_THINK, about["limit"] // 4) if "limit" in about else ROOM_TO_THINK
    match kind:
        case "openai":

            def ways(effort: str) -> tuple[dict[str, Any], ...]:
                shown, how = {"summary": "auto"}, {"effort": effort}
                return tuple({"reasoning": one} for one in (how | shown, how, shown))

            return Thinking(ways("medium"), ways("low"), room, always=True)
        case "google":  # the two can't be asked for together
            shown = {"google": {"thinking_config": {"include_thoughts": True}}}
            return Thinking(({"extra_body": shown},), ({"reasoning_effort": "low"},), room, always=True, back=False)
        case "openrouter":
            always = bool(about.get("always"))
            off = {"effort": about.get("least", "low")} if always else {"enabled": False}
            return Thinking(({"reasoning": {"enabled": True}},), ({"reasoning": off},), room, always)
        case "deepseek":
            return Thinking(({"thinking": {"type": "enabled"}},), ({"thinking": {"type": "disabled"}},), room)
    return Thinking(room=room, always=True)  # Anthropic has its own way


async def models_at(kind: str, address: str, key: str) -> list[dict[str, Any]]:
    """What can be used there. Complains like a model does when it doesn't work."""
    ask = {
        "anthropic": _anthropic, "google": _google, "openrouter": _openrouter, "ollama": _ollama, "lmstudio": _lmstudio,
    }.get(kind, _like_openai)  # fmt: skip
    found = await ask(address, key)
    away = is_cloud(kind) or not is_this_computer(address)
    return [{"away": away, **one} for one in found]


async def _get(address: str, path: str, headers: dict[str, str], **query: str) -> dict[str, Any]:
    try:
        async with client(address, headers, patience=30) as http:
            response = await http.get(path, params=query)
    except httpx2.HTTPError as error:
        raise connection_problem(error, False) from error
    except (httpx2.InvalidURL, UnicodeError) as error:
        raise ModelProblem("unreachable", "InvalidURL") from error
    if response.status_code != 200:
        raise complaint(response.status_code, response.text, response.headers.get("retry-after"))
    try:
        found = response.json()
    except (ValueError, RecursionError) as error:
        raise ModelProblem("broken", response.text[:200]) from error
    if not isinstance(found, dict):
        raise ModelProblem("broken", response.text[:200])
    return found


def bearer(key: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {key}"} if key else {}


async def _like_openai(address: str, key: str) -> list[dict[str, Any]]:
    found = await _get(address, "models", bearer(key))
    models = []
    for one in found.get("data") or []:
        name = str(one.get("id", ""))
        if not name or NOT_FOR_CHATS.search(name):
            continue
        about = one.get("meta") or {}
        limit = next(
            (
                value
                for value in (
                    about.get("n_ctx"), one.get("context_length"), one.get("context_window"), one.get("max_model_len"),
                    one.get("max_context_length"),
                )
                if isinstance(value, int) and value > 0
            ),
            UNKNOWN_LIMIT if not is_this_computer(address) else 8192,
        )  # fmt: skip
        models.append(model(name, limit=limit))
    return sorted(models, key=lambda one: one["name"])


async def _anthropic(address: str, key: str) -> list[dict[str, Any]]:
    headers = {"x-api-key": key, "anthropic-version": ANTHROPIC_VERSION}
    found = await _get(address, "models", headers, limit="1000")
    models = []
    for one in found.get("data") or []:
        can = one.get("capabilities") or {}
        adaptive = ((can.get("thinking") or {}).get("types") or {}).get("adaptive") or {}
        models.append(
            model(
                one["id"], one.get("display_name", ""), one.get("max_input_tokens") or 200_000,
                sees=(can.get("image_input") or {}).get("supported", True),
                thinks=bool(adaptive.get("supported")), most=one.get("max_tokens") or 32_000,
            )
        )  # fmt: skip
    return models


async def _google(address: str, key: str) -> list[dict[str, Any]]:
    found = await _get(address, "models", {"x-goog-api-key": key}, pageSize="1000")
    return [
        model(
            one["name"].removeprefix("models/"),
            one.get("displayName", ""),
            one.get("inputTokenLimit") or 0,
            **({"thinks": bool(one["thinking"])} if "thinking" in one else {}),
        )
        for one in found.get("models") or []
        if "generateContent" in (one.get("supportedGenerationMethods") or []) and not NOT_FOR_CHATS.search(one["name"])
    ]


async def _openrouter(address: str, key: str) -> list[dict[str, Any]]:
    # The list is open to everyone, so it says nothing about the key.
    await _get(address, "key", bearer(key))
    found = await _get(address, "models", bearer(key))
    models = []
    for one in found.get("data") or []:
        about = one.get("architecture") or {}
        if "text" not in (about.get("output_modalities") or ["text"]):
            continue
        sees = "image" in (about.get("input_modalities") or [])
        tools = "tools" in (one.get("supported_parameters") or ["tools"])
        more: dict[str, Any] = {"thinks": bool(one.get("reasoning"))}
        if about_thinking := one.get("reasoning"):
            can = about_thinking.get("supported_efforts") or []
            more["always"] = bool(about_thinking.get("mandatory"))
            more["least"] = next((effort for effort in EFFORTS if effort in can), "low")
        if most := (one.get("top_provider") or {}).get("max_completion_tokens"):
            more["most"] = most
        limit = one.get("context_length") or UNKNOWN_LIMIT
        models.append(model(one["id"], one.get("name", ""), limit, sees, tools=tools, **more))
    return models


async def _ollama(address: str, key: str) -> list[dict[str, Any]]:
    found = await _get(address, "api/tags", {})
    names = [one["name"] for one in found.get("models") or []]
    about = await asyncio.gather(*(_ollama_model(address, name) for name in names))
    elsewhere = {one["name"] for one in found.get("models") or [] if one.get("remote_host") or one.get("remote_model")}
    models = []
    for name, facts in zip(names, about, strict=True):
        can = facts.get("capabilities") or ["completion"]
        if "completion" not in can:
            continue
        limit = next(
            (value for key, value in (facts.get("model_info") or {}).items() if key.endswith(".context_length")), 4096
        )
        # Ollama passes some models on to its own cloud. That isn't this computer, whatever the address says.
        away = name in elsewhere or bool(facts.get("remote_host")) or name.endswith(("cloud", "-cloud"))
        models.append(
            model(
                name, name.removesuffix(":latest"), limit if away else min(limit, ROOM), "vision" in can,
                thinks="thinking" in can, tools="tools" in can, **({"away": True} if away else {"made_for": limit}),
            )
        )  # fmt: skip
    return models


async def _ollama_model(address: str, name: str) -> dict[str, Any]:
    try:
        async with client(address, {}, patience=30) as http:
            response = await http.post("api/show", json={"model": name})
            found = response.json() if response.status_code == 200 else {}
            return found if isinstance(found, dict) else {}
    except (httpx2.HTTPError, ValueError, RecursionError):
        return {}


async def _lmstudio(address: str, key: str) -> list[dict[str, Any]]:
    found = await _get(address, "api/v1/models", bearer(key))
    return [
        model(
            one["key"], one.get("display_name", ""), min(one.get("max_context_length") or 4096, ROOM),
            (one.get("capabilities") or {}).get("vision", False),
            tools=(one.get("capabilities") or {}).get("trained_for_tool_use", True),
            made_for=one.get("max_context_length") or 4096,
        )
        for one in found.get("models") or []
        if one.get("type") == "llm"
    ]  # fmt: skip


async def running(addresses: dict[str, str]) -> list[str]:
    """Which of the programs for local models answer on this computer right now."""

    async def answers(kind: str, path: str) -> bool:
        try:
            async with httpx2.AsyncClient(trust_env=False, timeout=1) as http:
                # LM Studio can be set to want a key, also for this.
                return (await http.get(addresses[kind] + path)).status_code in (200, 401)
        except httpx2.HTTPError:
            return False

    kinds = {"ollama": "/api/version", "lmstudio": "/api/v1/models"}
    there = await asyncio.gather(*(answers(kind, path) for kind, path in kinds.items()))
    return [kind for kind, found in zip(kinds, there, strict=True) if found]
