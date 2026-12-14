# Remote: handle-mcp on your phone

The Claude apps for iPhone and Android cannot start a program on your phone. They reach MCP servers over HTTPS, from Anthropic's cloud, as a **custom connector** you add once on claude.ai. So the server runs somewhere that is always on, and Claude calls it there:

```
Claude on iPhone ─▶ Anthropic's cloud ─▶ https://handle.example.dk/mcp ─▶ Cloudflare Tunnel ─▶ handle-mcp at home ─▶ the stores
```

`handle-mcp serve` is the same server and the same 14 tools as over stdio, over Streamable HTTP at `/mcp`. Every request needs `Authorization: Bearer <HANDLE_HTTP_TOKEN>` ([ADR 0022](adr/0022-a-remote-server-needs-a-token.md)). It still cannot order or pay: that code does not exist ([ADR 0001](adr/0001-the-human-always-pays.md)).

## Where to run it

**At home (recommended).** Any always-on machine with Docker: a NAS, a mini PC, a Raspberry Pi 4/5. The stores then see your own home connection, as when you use their websites. Cloudflare Tunnel connects outwards, so it works behind CGNAT and with no open port on the router.

**In the cloud.** Any container host with HTTPS and a persistent disk works too (Fly.io with a volume, Azure Container Apps, a VPS). Two things to know: a store may treat datacenter IPs more strictly than home ones (nemlig uses queue-it), and the login file must be `chmod 600` or the server refuses it. SMB shares such as Azure Files show every file as 0777 unless you mount them with `file_mode=0600`.

## Set it up at home

You need Docker, a domain on Cloudflare (a free plan is enough) and a claude.ai account with custom connectors.

**1. A token.** Long and random. It is the only thing between the internet and your cart:

```sh
openssl rand -hex 32
```

**2. A tunnel.** In the Cloudflare dashboard, create a tunnel of type *cloudflared* (Zero Trust → Networks → Tunnels) and copy its token. Add a public hostname, e.g. `handle.example.dk`, with service `http://handle:8000`.

**3. `.env`** next to `compose.yaml` (it is in `.gitignore`):

```sh
HANDLE_HTTP_TOKEN=<the token from step 1>
TUNNEL_TOKEN=<the tunnel token from step 2>
HANDLE_STORES=nemlig,bilkatogo
```

**4. Start it:**

```sh
docker compose up -d --build
```

**5. Log in to each store, once.** In a container there is no OS keychain, so the session goes to a file in the `handle-data` volume (`chmod 600`). The password is used for this one login and never saved ([ADR 0003](adr/0003-save-the-session-not-the-password.md)). Read it without echo, so it stays out of your shell history:

```sh
read -rp "Email: " HANDLE_NEMLIG_EMAIL; read -rsp "Kodeord: " HANDLE_NEMLIG_PASSWORD; echo
export HANDLE_NEMLIG_EMAIL HANDLE_NEMLIG_PASSWORD
docker compose run --rm -e HANDLE_NEMLIG_EMAIL -e HANDLE_NEMLIG_PASSWORD handle login nemlig --from-env
unset HANDLE_NEMLIG_PASSWORD
```

Same for `bilkatogo` (`HANDLE_BILKATOGO_EMAIL` / `_PASSWORD`). For `rema1000` also set `HANDLE_REMA1000_STORE_ID` in `.env`. When a session expires (nemlig: about once a year), a tool answer says so: run the login again. The server reads the file on the next call; no restart.

**6. Check it from outside:**

```sh
curl https://handle.example.dk/healthz                     # ok
curl -s -o /dev/null -w "%{http_code}\n" -X POST https://handle.example.dk/mcp   # 401
```

**7. Add it to Claude.** On claude.ai in a browser: Customize → Connectors → Add custom connector.

- URL: `https://handle.example.dk/mcp`
- Sign-in: API key, header `Authorization: Bearer`, the token from step 1.

The connector then shows up in the Claude app on your iPhone. Turn it on in a chat and ask: *"Hvad er på tilbud i denne uge?"* Keep the two write tools (`set_cart_quantities`, `add_recipe_to_cart`) on "ask before use" in the connector's tool permissions.

## Azure Container Apps

No machine at home: a Container App that scales to zero, so it costs nothing while idle, gives the HTTPS address itself (`https://<app>.<env>.<region>.azurecontainerapps.io/mcp`), with no domain or tunnel.

- Image in Azure Container Registry (`az acr build`), pulled by a managed identity: no registry password.
- `/data` on an Azure Files share mounted with `dir_mode=0700,file_mode=0600,uid=10001,gid=10001`, so the login files keep the modes the server demands.
- `minReplicas: 0`, `maxReplicas: 1`: REMA 1000 renews its login every hour, and two replicas would race for the refresh token.
- `HANDLE_HTTP_TOKEN` as a Container Apps secret.

**Log in from a phone.** Open the Container App's console in the Azure portal (Monitoring → Console, `/bin/sh`) and type, per store:

```sh
handle-login nemlig
```

It asks for email and password and saves only the session on the share. The console needs a running replica: open `/healthz` first, or set the minimum to 1 while you log in.

A host that keeps secrets but has no disk can instead put a login file's JSON in `HANDLE_<STORE>_SESSION`. It is never written back, so not for REMA 1000.

## Without a domain, to try it

A quick tunnel gives a random `trycloudflare.com` address with no account. It changes on every start, so it is for a test only:

```sh
docker build -t handle-mcp .
docker run -d --name handle -p 127.0.0.1:8000:8000 -e HANDLE_HTTP_TOKEN -v handle-data:/data handle-mcp
cloudflared tunnel --url http://localhost:8000
```

## Without Docker

```sh
HANDLE_HTTP_TOKEN=... uvx --from git+https://github.com/<you>/handle-mcp handle-mcp serve --port 8000
```

It listens on 127.0.0.1 unless you pass `--host 0.0.0.0` or set `HANDLE_HTTP_HOST`. Logins as in [setup](setup.md): the keychain works here.

## Security

- Rotate the token if it leaks: a new one in `.env`, `docker compose up -d`, and the same one in the connector.
- A refused request is logged with its path, never with the token.
- Want fewer callers to reach it at all? Allow only [Anthropic's IP ranges](https://platform.claude.com/docs/en/api/ip-addresses) with a Cloudflare WAF rule on the hostname.
- Cloudflare's bot challenges can block Claude's requests. If the connector cannot connect but `curl` works, turn them off for this hostname.
