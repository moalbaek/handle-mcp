# handle-mcp as a remote MCP server: `handle-mcp serve` on port 8000, logins in /data.
# See docs/remote.md.
FROM python:3.12-slim

COPY --from=ghcr.io/astral-sh/uv:0.9 /uv /usr/local/bin/uv

WORKDIR /app
COPY pyproject.toml uv.lock README.md ./
COPY src ./src
RUN uv sync --frozen --no-dev --no-cache
COPY docker/handle-login /usr/local/bin/handle-login
RUN chmod 755 /usr/local/bin/handle-login

# No OS keychain in a container: logins live as session files in the /data volume (chmod 600).
# The "fail" backend makes the keychain say no at once, so `login <store>` without --from-env
# says it saved nothing instead of pretending, and the server goes straight to the file.
ENV PATH=/app/.venv/bin:$PATH \
    HANDLE_CONFIG_DIR=/data \
    PYTHON_KEYRING_BACKEND=keyring.backends.fail.Keyring \
    HANDLE_HTTP_HOST=0.0.0.0 \
    HANDLE_HTTP_PORT=8000

RUN useradd --uid 10001 --create-home handle && mkdir /data && chown handle /data && chmod 700 /data
USER handle
VOLUME /data
EXPOSE 8000

HEALTHCHECK --interval=60s --timeout=5s --start-period=10s \
    CMD python -c "import os, urllib.request as u; u.urlopen('http://127.0.0.1:%s/healthz' % os.environ['HANDLE_HTTP_PORT'])"

ENTRYPOINT ["handle-mcp"]
CMD ["serve"]
