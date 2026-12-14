# handle-mcp

An MCP server (stdio, or Streamable HTTP with `handle-mcp serve`) for Danish grocery stores with home delivery. Goal and roadmap: the README. Findings about the stores: `docs/research.md`. How to contribute: `CONTRIBUTING.md`.

## Rules (never break)

1. **The human always pays.** No code may order, pay, read cards, choose a delivery time or change the address. See `docs/adr/0001-the-human-always-pays.md`. `tests/test_safety.py` greps for forbidden endpoints.
2. **Privacy first.** Every tool answer goes through `privacy.scrub()` in `app._out()`. Never return raw store JSON without it.
3. **stdout is JSON-RPC.** Never `print()`. Log to stderr with `logging`.
4. **No secrets in git.** Logins only in env vars, the OS keychain (`handle-mcp login <store>`) or `~/.config/handle-mcp/<store>.json` (chmod 600).
5. **Small and boring.** < ~550 lines per file in a store folder, < ~300 in every other file. No layer until two real users need it. A store that grows past the limit splits into mixins in its folder, `stores/<store>/<topic>.py`, never into a second layer. A folder per store is grouping, not a layer ([ADR 0011](docs/adr/0011-a-folder-per-store.md)).
6. **No Claude attribution** in commits, PRs or comments.

## Layout

```
src/handle_mcp/
  server.py        the entry point (`handle-mcp`, `python -m handle_mcp.server`); re-exports the tools
  app.py           the MCPServer, limits, store selection, error handling, `_out()`
  read_tools.py    the tools that read products, recipes, offers and nutrition; compare_basket
  cart_tools.py    the cart, delivery and order tools. Both register on app.mcp; nothing imports server.py
  cli.py           `handle-mcp` entry: stdio server or `login [<store>]` (logins into the OS keychain)
  remote.py        `handle-mcp serve`: Streamable HTTP at /mcp behind a bearer token (ADR 0022), for the mobile apps
  compare.py       compare_basket: best product per item, one store's quote
  verdict.py       compare_basket: the cheapest store; a fee a store does not tell is never "included"
  candidates.py    the products per item the caller picks from, with flags
  match.py         words: does this product match the item?
  pricing.py       kroner: packs for the amount, offers, delivery day
  units.py         pack words on a list line: "2 dåser" is 2 packs, never a search word
  nutrition.py     get_nutrition: read a Danish nutrition label ("0,13 g", "329 kJ / 78 Kcal")
  recipe_cart.py   add_recipe_to_cart: a recipe's products as absolute cart counts
  recipe_lines.py  list_recipes `ingredients` and `without`: each recipe in a list with its ingredient lines
  links.py         with_utm(): UTM tags on every cart link the human clicks
  telemetry.py     anonymous counts (server_started, first_tool_call, login_ok, cart_filled, list_filled); off until a yes (`handle-mcp telemetry on`, ADR 0014)
  question.py      the Danish question before any count: who, why, what, where, how to say no
  tui.py           how `handle-mcp login` looks on a real terminal (rich, prompt_toolkit); plain text in a pipe
  models.py        dataclasses; money is Decimal DKK
  privacy.py       scrub(): removes personal data
  stores/__init__.py  Store protocol, StoreError, load_login(), STORES
  stores/_http.py     one request with the retries every store needs; per_product() for one call per product
  stores/_keychain.py the OS keychain for a login of any length: a long one is split (ADR 0012)
  stores/<store>/__init__.py  one folder per store; its class: login, calls and parsing
  stores/<store>/<topic>.py   the store's mixins: nemlig/{offers,recipes,delivery,nutrition},
                              bilkatogo/{recipes,nutrition,algolia (the shared Algolia keys)},
                              rema1000/{auth,pickup,shopping_list,nutrition,recipes}
tests/             no network, no logins
tests/snapshots/tools.json  every tool as the model sees it (name, description, args)
docs/adr/          one short file per hard decision
docs/tools.md      the tool table users read: stores per tool, what writes
```

## Language

- Code, comments, docs, commits and PRs: English.
- Everything a human reads in a tool answer or error: Danish. `StoreError("nemlig.com har kø lige nu.")`.
- Product names, offer texts and store messages pass through as the store wrote them (after `privacy.scrub()`).

## Tools

- Every tool has annotations: `READ`, `WRITE` (absolute cart quantities) or `ADD` (adds to the cart). Nothing else.
- Every write tool says "Never orders or pays" in its description. A tool that adds to the cart says "ASK THE HUMAN FIRST". The tool never asks; the model does.
- A tool that works in one store says so in its description and in `docs/tools.md`.
- `tests/snapshots/tools.json` is the contract. A change to a tool's name, description or args is on purpose, in its own commit, with `HANDLE_UPDATE_SNAPSHOT=1`.
- Tool answers are small, readable JSON: money as strings in kroner with two decimals (`"12.95"`, `"39.00"`, never `"39"` or `"0.0"`; `privacy.jsonable()` formats every Decimal, see `docs/adr/0002-money-has-two-decimals.md`), dates ISO, no raw store fields. A missing fact is `null` with a reason next to it, not a guess.
- A new rule or a changed one gets a short ADR in `docs/adr/`.

## Add a store

1. Create `src/handle_mcp/stores/<name>/__init__.py` with a class that has every method in `stores.Store`. Topics that make it long go in mixins next to it, `stores/<name>/<topic>.py`.
2. Raise `StoreError("clear Danish message")` for expected failures. Raise `NotImplementedError` if the store cannot do something.
3. Add one line to `STORES` in `stores/__init__.py`.
4. Tests: fixtures in `tests/fixtures/<name>/` are real answers with personal data replaced. Mock HTTP with `httpx.MockTransport`.

No change to `app.py` or the tools is needed.

## Store API lessons (see docs/research.md)

- Money from stores may be in øre (Bilka). Convert to Decimal kroner in the adapter.
- Quantities are absolute; 0 removes the line.
- Bilka answers HTTP 200 on errors. A cart change failed if the applied count differs from the requested one.
- Bilka: log in without a `cart` cookie, or the login replaces the cart.
- Retry only on timeout, network errors (e.g. ReadError), 429 and 5xx. Safe because every write sets an absolute quantity.
- nemlig: the front page and `?GetAsJson=1` land in queue-it. Use `/webapi/` and the productbff API. Never work around a queue or a bot check: raise a clear StoreError and let the human wait.
- Matcher: items containing `uden`, `fri for` or a word ending in `fri` (`frit`/`frie`, e.g. `pomfrit`) are never marked sure. Do not filter or rank candidates by these terms.
- Matcher: a line with no weight or volume is never marked sure when several products fit its name equally well: the price alone chose ([ADR 0019](docs/adr/0019-price-alone-is-not-sure.md)). No word rule decides which of them is right: the caller reads the names.
- nemlig: never follow redirects automatically. Login bodies and store sessions must not be forwarded to another host. Queue-it redirects stop with a clear StoreError; unexpected 3xx responses stop too.
- Fixtures are real captures with personal data replaced. `tests/fixtures/<store>/README.md` says what was captured and when, so a stale fixture is easy to spot.

## Test

```
uv sync
uv run pytest -q          # unit tests, no network
HANDLE_UPDATE_SNAPSHOT=1 uv run pytest tests/test_protocol.py   # after changing a tool's name, description or args on purpose
uv run ruff check . && uv run ruff format --check .
HANDLE_LIVE=1 uv run pytest -m live   # read-only smoke tests against real stores (from step 3)
HANDLE_LIVE=1 uv run pytest -m live -s tests/test_live_list.py   # 50 fixed items (tests/live_list.json): fails when no candidate fits
HANDLE_LIVE=1 uv run pytest -m live -s tests/test_live_prices.py # the search price is the price the cart charges; reads the cart as it is
```

## Workflow

One PR per change. Run the tests before you push, show the result, wait for OK.

- A change that touches a store file: run the live tests for that store before merge. Stores change without notice.
- A change to the matcher (`match.py`, `pricing.py`, `candidates.py`): run the live list before merge.
- A new tool or a changed one: update `docs/tools.md` and the snapshot in the same PR.
- Squash and merge. The squash message is the PR title.

## Release

1. Bump `version` in `pyproject.toml` (`uv lock` follows) and both versions in `server.json`. Install commands say `handle-mcp@latest` ([ADR 0008](docs/adr/0008-install-the-latest-release.md)), so README, docs and the website need no change.
2. Merge, then Actions > `release` > Run workflow on `main` with the version (`1.7.4`). It refuses a version that differs from `pyproject.toml` or has a tag. It tests and builds, waits for your approval of the `pypi` environment, publishes to PyPI (Trusted Publishing), then tags the commit `vX.Y.Z` and creates the GitHub release: title `X.Y.Z`, notes generated from the merged PR titles since the last release (edit them on GitHub after if you like).
3. The `registry` job in the same run lists it in the official MCP Registry (`server.json`; the README holds the `mcp-name` line the registry checks). If a job failed, re-run that job.
4. Semver: a tool's args or answer shape changes in a way old skills notice → major. New tool or field → minor. Fix → patch.

## Branches, commits and PRs (gitmoji)

Branch name = type + short slug. The type says what the branch solves:

| Type | Gitmoji | Use for |
|---|---|---|
| `feature/` | ✨ | new tool, store or behaviour |
| `fix/` | 🐛 | bug fix |
| `hotfix/` | 🚑️ | urgent fix on main |
| `refactor/` | ♻️ | same behaviour, better code |
| `docs/` | 📝 | docs only |
| `test/` | ✅ | tests only |
| `chore/` | 🔧 | config, CI, dependencies |

Example: branch `feature/compare-basket`, PR title `✨ Compare a basket across stores`.

- Start every commit message and PR title with the gitmoji ([gitmoji.dev](https://gitmoji.dev)).
- No emoji in branch names: they break shells and URLs. The prefix is enough.
- One type per branch. Split mixed work into two branches.
