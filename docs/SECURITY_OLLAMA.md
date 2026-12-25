# Ollama Transport Security Model

## Default Plaintext Loopback Behavior

By default, Squirrel connects to `http://127.0.0.1:11434` over plaintext HTTP on the loopback interface.
- Queries and authorized source text are sent in plaintext over loopback to the local Ollama daemon.
- Digest pinning (`memengine.v2.hybrid.PIN`) verifies that the configured model tag matches the expected manifest digest, but it **does not authenticate the server** or protect against a rogue listener on the local host.
- Plaintext loopback is therefore acceptable only on a trusted, single-tenant, or isolated evaluation host.

## Configuration Environment Variables

| Variable | Default | Description |
|---|---|---|
| `SQUIRREL_OLLAMA_URL` | `http://127.0.0.1:11434` | Base URL (`http://` or `https://`) for the Ollama API. Embedded `user:pass@` URL credentials are rejected. |
| `SQUIRREL_OLLAMA_TOKEN` | *(unset)* | Optional Bearer token sent as `Authorization: Bearer <token>`. Never logged or echoed in error messages. |
| `SQUIRREL_OLLAMA_ALLOW_REMOTE` | `0` | Must be set to `1` to allow any non-loopback hostname (hosts other than `127.0.0.1`, `localhost`, or `::1`). |

## Hardening Non-Loopback Deployments

When running Ollama on a separate host or shared network:
1. Terminate **TLS** (`https://`) at a reverse proxy (e.g., Caddy or nginx) in front of Ollama, or enforce mutual TLS (mTLS) between the Squirrel host and the inference host.
2. Require **Bearer token authentication** at the proxy and supply the secret exclusively via `SQUIRREL_OLLAMA_TOKEN` (never in `SQUIRREL_OLLAMA_URL`).
3. Explicitly opt in with `SQUIRREL_OLLAMA_ALLOW_REMOTE=1` only when TLS and authentication are active.
4. Keep Ollama bound to loopback (`OLLAMA_HOST=127.0.0.1:11434`) behind the proxy so unauthenticated direct access is blocked.
