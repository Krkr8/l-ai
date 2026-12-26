"""Runs a pretend server as a program of its own."""

import argparse
import socket
from typing import Any

import uvicorn


def serve(app: Any, port: int) -> None:
    """Says on which port it is. With `--port 0` that is any free one, and nobody else can take it in between."""
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=port)
    with socket.create_server(("127.0.0.1", parser.parse_args().port)) as place:
        print(place.getsockname()[1], flush=True)
        uvicorn.Server(uvicorn.Config(app, log_level="warning")).run(sockets=[place])
