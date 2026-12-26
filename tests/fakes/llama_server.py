"""Stands in for llama-server. The name of the model file says how it behaves: `dies`, `narrow`, `lazy`, or well."""

import argparse
import asyncio
import os
import sys
import time

import uvicorn
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route

from model_server import FakeModels

parser = argparse.ArgumentParser()
parser.add_argument("--model")
parser.add_argument("--port", type=int)
parser.add_argument("--ctx-size", type=int)
options, _ = parser.parse_known_args()

print("load_tensors: offloaded 12/12 layers to GPU", flush=True)
if "dies" in options.model:
    print("llama_model_load: error: unknown model architecture: 'dies'", flush=True)
    sys.exit(1)
if "narrow" in options.model and options.ctx_size > 16_384:
    print("ggml_backend_cpu_buffer_type_alloc_buffer: failed to allocate buffer", flush=True)
    sys.exit(1)
start = time.monotonic()
fake = FakeModels()


async def health(_: Request) -> Response:
    ready = time.monotonic() - start > (3 if "lazy" in options.model else 0.1)
    return JSONResponse({"status": "ok"} if ready else {"error": {"message": "Loading model"}}, 200 if ready else 503)


async def props(_: Request) -> Response:
    return JSONResponse({"default_generation_settings": {"n_ctx": options.ctx_size}})


async def chat(request: Request) -> Response:
    if request.headers.get("authorization") != f"Bearer {os.environ['LLAMA_API_KEY']}":
        return JSONResponse({"error": {"message": "Invalid API Key"}}, 401)
    body = await request.json()
    if "crash now" in str(body["messages"][-1]):
        asyncio.get_running_loop().call_later(0.2, os._exit, 1)
    asked = str([one["content"] for one in body["messages"] if one["role"] == "user"][-1])
    kind = "slow" if "slowly" in asked else "doer" if "call " in asked else "echo"
    request._json = body | {"model": kind}
    return await fake.openai(request)


app = fake.app()
app.router.routes[:0] = [
    Route("/health", health),
    Route("/props", props),
    Route("/v1/chat/completions", chat, methods=["POST"]),
]
uvicorn.run(app, host="127.0.0.1", port=options.port, log_level="warning")
