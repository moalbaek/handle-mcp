# 0022: A remote server needs a token

`handle-mcp serve` runs the tools over Streamable HTTP at `/mcp`, for clients that cannot start a local process: the Claude mobile apps and claude.ai, through a custom connector. It never starts without `HANDLE_HTTP_TOKEN` of at least 32 characters, and every request without `Authorization: Bearer <token>` gets 401. Only `/healthz` is open, and it says nothing but "ok".

## Why

Over stdio, only the human's own machine can call the server. Over HTTP, anyone who finds the URL can, and the server holds a logged-in session: it can read order history and change the cart. A static bearer token is what claude.ai custom connectors support next to OAuth, and it is one line of config. OAuth would be a layer no user needs yet.

Stateless and JSON responses: no MCP session lives in the server, so a restart or a proxy that buffers server-sent events breaks nothing. No tool streams.

## Consequences

- DNS-rebinding protection is off for HTTP: the Host header is the public name a tunnel forwards, and a rebinding page in a browser cannot send the token.
- The token compares in constant time and is never logged.
- In a container there is no keychain. Logins go to `HANDLE_CONFIG_DIR` with `--from-env`, as on any headless machine. The image sets keyring's `fail` backend, so a plain `login` says it saved nothing instead of pretending.
- Everything else is unchanged: the same tools, `privacy.scrub()` on every answer, no code that orders or pays.
