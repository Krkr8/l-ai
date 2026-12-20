"""Signs in to connectors. The library checks PKCE, `state`, `iss` and `resource`, and refreshes what it got."""

import asyncio
import time
from collections.abc import Callable
from contextvars import ContextVar
from dataclasses import dataclass
from ipaddress import ip_address

import httpx2
from mcp.client.oauth import (
    AuthContext,
    AuthorizationFailedError,
    BearerAuth,
    Challenge,
    OAuthApp,
    OAuthError,
    OAuthUnavailableError,
    PreRegistrationRequiredError,
    RegisteredClient,
    ServerSettings,
    StoreKey,
    UserAuth,
)

from .models.base import is_this_computer
from .store import Store
from .vault import Vault

FIXED = "http://127.0.0.1:8750/callback"  # what people write down when they register L-Ai somewhere by hand
BEGUN = 60 * 60  # seconds a sign-in may take
ME = "me"  # there is one person, in one app
_from_here = ContextVar("_from_here", default=False)  # whether the connector itself runs on this computer


class SignInProblem(Exception):
    """[code]: needs_client_id, declined, too_late, port_taken, sign_in_away or no_sign_in."""

    def __init__(self, code: str, detail: str = "") -> None:
        super().__init__(code)
        self.code = code
        self.detail = detail[:300]


@dataclass(frozen=True)
class Where:
    """What is known about a connector before signing in."""

    address: str
    client_id: str | None
    issuer: str | None


class Kept:
    """Keeps what belongs to a sign-in in the vault, as the library wants it."""

    def __init__(self, vault: Vault) -> None:
        self.vault = vault
        self._one_at_a_time = asyncio.Lock()

    async def get(self, key: StoreKey) -> str | None:
        return await self.vault.get(f"oauth:{key}")

    async def compare_and_set(self, key: StoreKey, expected: str | None, value: str | None, ttl: int | None) -> bool:
        name = f"oauth:{key}"
        async with self._one_at_a_time:
            if await self.vault.get(name) != expected:
                return False
            if value is None:
                self.vault.forget(name)
            else:
                await self.vault.keep(name, value, until=time.time() + ttl if ttl else None)
            return True


class Signing:
    def __init__(
        self, store: Store, vault: Vault, port: int, description: str, where: Callable[[str], Where | None]
    ) -> None:
        """[description] is the public page about this client, for servers that want to read it there."""
        self.store = store
        self.vault = vault
        self.port = port
        self.where = where
        self._local: set[str] = set()  # sign-ins of connectors on this computer, by their `state`
        self.app = OAuthApp(
            "L-Ai",
            store=Kept(vault),
            # A path of its own for each place to sign in, so that none can pass off its answer as another's.
            redirect_uri=f"http://127.0.0.1:{port}/callback/{{issuer_hash}}",
            client_metadata_url=description or None,
            registration_params={"client_uri": "https://github.com/Krkr8/l-ai"},
            server_settings=self._settings,
            http_client_factory=_client,
        )

    async def _settings(self, context: AuthContext) -> ServerSettings | None:
        about = self.where(context.account or "")
        if not about or not about.client_id:
            return None
        if not about.issuer:
            return ServerSettings(redirect_uri=FIXED, allow_fixed_redirect_uri=True)  # enough to find the issuer
        secret = await self.vault.get(f"connector:{context.account}:secret")
        client = RegisteredClient(issuer=about.issuer, client_id=about.client_id, client_secret=secret)
        return ServerSettings(client=client, redirect_uri=FIXED, allow_fixed_redirect_uri=True)

    def _auth(self, connector: str, about: Where | None = None) -> UserAuth:
        about = about or self.where(connector)
        assert about is not None
        _from_here.set(is_this_computer(about.address))
        return self.app.auth(about.address, user_id=ME, account=connector)

    async def auth(self, connector: str, by_token: bool) -> httpx2.Auth:
        if by_token:
            return BearerAuth(await self.vault.get(f"connector:{connector}:token") or "")
        return self._auth(connector)

    async def begin(self, connector: str, challenge: Challenge | None) -> str:
        """The address where the person signs in."""
        about = self.where(connector)
        assert about is not None
        if about.client_id and self.port != 8750:
            raise SignInProblem("port_taken")
        auth = self._auth(connector)
        try:
            if about.client_id and not about.issuer:
                issuer = (await auth.discover()).authorization_server.issuer
                self.store.run("UPDATE connectors SET issuer = ? WHERE id = ?", issuer, connector)
            request = await auth.start_authorization(challenge, session_id=ME)
        except PreRegistrationRequiredError as error:
            raise SignInProblem("needs_client_id", error.issuer) from error
        except OAuthUnavailableError as error:
            raise SignInProblem("sign_in_away", str(error)) from error
        except OAuthError as error:
            raise SignInProblem("no_sign_in", str(error)) from error
        if not httpx2.URL(request.url).scheme == "https" and not is_this_computer(request.url):
            raise SignInProblem("no_sign_in", "not a safe address")
        state = httpx2.URL(request.url).params.get("state", "")
        if is_this_computer(about.address):
            self._local.add(state)
        await self.vault.keep(f"signing:{state}", connector, until=time.time() + BEGUN)
        return request.url

    async def finish(self, address: str) -> str:
        """Takes the answer the browser brought back. Says which connector it was for."""
        begun = f"signing:{httpx2.URL(address).params.get('state', '')}"
        connector = await self.vault.get(begun)
        self.vault.forget(begun)
        about = self.where(connector) if connector else None
        if connector and about is None:
            raise SignInProblem("too_late")  # it was removed, so nobody needs the access any more
        # The browser comes back in a request of its own, which doesn't know yet where the connector is.
        _from_here.set(httpx2.URL(address).params.get("state") in self._local)
        try:
            done = await self.app.finish_authorization(address, user_id=ME, session_id=ME)
        except AuthorizationFailedError as error:
            codes = {"access_denied": "declined", "network_error": "sign_in_away"}
            raise SignInProblem(codes.get(error.reason, "too_late"), error.reason) from error
        except OAuthUnavailableError as error:
            raise SignInProblem("sign_in_away", str(error)) from error
        except OAuthError as error:
            raise SignInProblem("no_sign_in", str(error)) from error
        if connector and self.where(connector) is None:  # removed while the access was on its way
            await self.forget(connector, about=about)
            raise SignInProblem("too_late")
        return done.account or ""

    async def forget(self, connector: str, tell_them: bool = True, about: Where | None = None) -> None:
        """Gives the access back, and deletes it here in any case. [about] is needed when the connector is gone."""
        auth = self._auth(connector, about)
        try:
            async with asyncio.timeout(10):
                await auth.delete_tokens(revoke=tell_them)
        except (OAuthError, TimeoutError):
            await auth.delete_tokens(revoke=False)


def _client() -> httpx2.AsyncClient:
    """For finding the place to sign in. A connector names it, so it must not lead into this computer or network."""

    async def check(request: httpx2.Request) -> None:
        if not _from_here.get() and _is_inside(request.url.host):
            raise httpx2.ConnectError("An address inside this network was refused.", request=request)

    return httpx2.AsyncClient(
        timeout=httpx2.Timeout(20, connect=10), trust_env=not _from_here.get(), event_hooks={"request": [check]}
    )


def _is_inside(host: str) -> bool:
    if host == "localhost" or host.endswith((".localhost", ".local", ".internal")):
        return True
    try:
        return not ip_address(host.strip("[]")).is_global
    except ValueError:
        return False
