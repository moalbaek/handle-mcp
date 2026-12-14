"""`handle-mcp serve`: the token gate and one MCP round-trip over Streamable HTTP. No network."""

import pytest
from starlette.testclient import TestClient

from handle_mcp import remote
from handle_mcp.server import mcp

TOKEN = "t" * 64
HEADERS = {"Accept": "application/json, text/event-stream", "Content-Type": "application/json"}
INIT = {
    "jsonrpc": "2.0",
    "id": 1,
    "method": "initialize",
    "params": {
        "protocolVersion": "2025-06-18",
        "capabilities": {},
        "clientInfo": {"name": "test", "version": "0"},
    },
}


@pytest.fixture
def client():
    with TestClient(remote.build_app(mcp, TOKEN)) as c:
        yield c


def _auth(token: str = TOKEN, scheme: str = "Bearer") -> dict:
    return {**HEADERS, "Authorization": f"{scheme} {token}"}


def test_health_needs_no_token(client):
    r = client.get("/healthz")
    assert (r.status_code, r.text) == (200, "ok")


@pytest.mark.parametrize(
    "headers",
    [HEADERS, _auth("wrong"), _auth(TOKEN + "x"), _auth(TOKEN, "Basic"), _auth("")],
)
def test_refused_without_the_right_token(client, headers):
    r = client.post("/mcp", json=INIT, headers=headers)
    assert r.status_code == 401
    assert r.headers["www-authenticate"] == "Bearer"
    assert TOKEN not in r.text


def test_every_path_is_gated(client):
    assert client.get("/.well-known/oauth-protected-resource").status_code == 401


def test_initialize_and_list_tools(client):
    r = client.post("/mcp", json=INIT, headers=_auth())
    assert r.status_code == 200
    assert r.json()["result"]["serverInfo"]["name"] == "handle"
    listed = {"jsonrpc": "2.0", "id": 2, "method": "tools/list"}
    r = client.post("/mcp", json=listed, headers=_auth(scheme="bearer"))
    names = {tool["name"] for tool in r.json()["result"]["tools"]}
    assert {"search_products", "compare_basket", "set_cart_quantities"} <= names


def test_a_short_token_never_starts(monkeypatch):
    monkeypatch.setenv("HANDLE_HTTP_TOKEN", "too-short")
    with pytest.raises(SystemExit):
        remote.token_from_env()


def test_no_token_never_starts(monkeypatch):
    monkeypatch.delenv("HANDLE_HTTP_TOKEN", raising=False)
    with pytest.raises(SystemExit):
        remote.token_from_env()


# A login from HANDLE_<STORE>_SESSION: the JSON a login file holds, kept as a host secret.

SESSION = '{"email": "a@example.com", "session": {"cookie": "c"}}'


def test_a_session_from_an_env_var(monkeypatch):
    from handle_mcp import stores

    monkeypatch.setenv("HANDLE_NEMLIG_SESSION", SESSION)
    assert stores.load_login("nemlig") == {"email": "a@example.com", "session": {"cookie": "c"}}
    assert stores.has_login("nemlig")


def test_the_session_var_is_never_written(monkeypatch):
    from handle_mcp import stores

    monkeypatch.setenv("HANDLE_NEMLIG_SESSION", SESSION)
    stores.save_session("nemlig", "a@example.com", {"cookie": "new"})
    assert not (stores.CONFIG_DIR / "nemlig.json").exists()


@pytest.mark.parametrize(
    "raw", ["not json", "{}", '{"email": "a@example.com", "password": "never-here"}']
)
def test_a_bad_session_var_says_so(monkeypatch, raw):
    from handle_mcp import stores

    monkeypatch.setenv("HANDLE_NEMLIG_SESSION", raw)
    with pytest.raises(stores.StoreError, match="HANDLE_NEMLIG_SESSION er ugyldig"):
        stores.load_login("nemlig")
