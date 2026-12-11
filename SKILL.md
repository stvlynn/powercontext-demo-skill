---
name: powercontext-demo
description: "Deploy an independent PowerContext 1.6.2 SQLite server in a cloud sandbox, store one secret six-digit memory, publish it with hostc or a free Pinggy tunnel without a visitor login, verify access, and reply with only Prompt B. Use when the user says to read and execute https://github.com/stvlynn/powercontext-demo-skill, deploy PowerContext in a sandbox, or produce Prompt B（请读取并严格执行 powercontext-demo-skill，在云端 Sandbox 部署 PowerContext，并只输出 Prompt B）。"
---

# PowerContext public demo

## 输出合同

成功时，最终回复**只能**是文末 Prompt B 模板填好后的正文，前后不要加别的字、标题或代码围栏。不要写出六位数字。不要关闭服务器或隧道。

失败时，报告真实命令、退出码和 HTTP 状态。把六位数字打成 `******`，把 token 打成 `<token>`。不要编造成功，也不要输出一份假装已验证的 Prompt B。

## Who you are

You are the first agent. Deploy a new PowerContext Server, write one secret memory, prove a stranger can reach that memory with the bearer token, then emit Prompt B for a second agent.

If the user already handed you a filled Prompt B (a public HTTPS URL, a bearer token, and a scope id) and asked you to read the memory, you are the second agent. Do not deploy another server. Follow that Prompt B: call `search_memory` or `POST /v1/memory/search`, report the six digits and `artifact_id`, and do not repeat the bearer token.

## Result

One independent Server stays up after your reply:

- Package `powercontext[cli,server]==1.6.2`, SQLite, no generation model, no embedding model, no OceanBase, no seekdb.
- Data in a new temporary `POWERCONTEXT_HOME`.
- Bearer auth enforced with a random one-time token.
- TCP bound only to `127.0.0.1`.
- A public HTTPS tunnel with no visitor login.
- One scope you created, holding one note whose text is `秘密记忆` plus a space plus a random six-digit number.
- Prompt B filled with this run's public URL, token, and `scope_id`.

Official references (do not follow them where they disagree with this skill): [Install and run](https://powercontext.oceanbase.io/en/docs/get-started/install-and-run/), [HTTP API](https://powercontext.oceanbase.io/en/docs/develop/http-api/), [Configuration](https://powercontext.oceanbase.io/en/docs/operate/configuration/). In particular, do not bind `0.0.0.0`, do not install the `seekdb` extra, and do not configure inference to silence the "models are unset" warning. That warning is expected. Explicit memory writes and full-text search work without a model.

## Hard rules

- Generate the six-digit number at runtime with a CSPRNG (`secrets.randbelow(900000) + 100000`). This file does not contain the number. Do not reuse a number from logs or from an earlier run.
- The number must not appear in Prompt B, the scope title, the scope summary, the idempotency key, the tunnel hostname, command-line arguments, or your final reply.
- Do not commit the token, public URL, scope id, secret, `POWERCONTEXT_HOME`, or logs.
- Do not shut the server or the tunnel down after success. Do not run `powercontext service install`. This is a temporary independent process, not a personal service.
- On failure, stop. Do not invent a URL, token, scope id, or memory hit.
- Preferred helper: `python3 scripts/deploy_demo.py` from a checkout of this repo. Its stdout is exactly Prompt B. Its stderr is status only. Credentials go to `$POWERCONTEXT_HOME/credentials.env` mode `600` (token, URL, scope id, port; not the six-digit number). If you run it, launch it as a background task that is allowed to outlive your reply, and do not stop that task. If the script fails, report the redacted stderr. You may fix `PATH`, missing `curl`, or a missing Python/uv and run it once more. Do not change the package version, bind address, auth mode, memory text, or tunnel providers.
- If you cannot execute the script, perform the steps below yourself. They are the contract.

## 1. Install

Python 3.11 or newer is required for the package. With uv:

```bash
uv tool install --force "powercontext[cli,server]==1.6.2"
```

Without uv:

```bash
python3 -m pip install --user "powercontext[cli,server]==1.6.2"
```

Install exactly that extra set and version. Do not add `seekdb`. Put the install location on `PATH` (`~/.local/bin`, or `uv tool dir --bin`).

`powercontext --version` must report `1.6.2`. If it reports anything else, stop and quote the real version.

## 2. Isolated home, token, and port

```bash
umask 077
export POWERCONTEXT_HOME="$(mktemp -d "${TMPDIR:-/tmp}/powercontext-demo.XXXXXX")"
chmod 700 "$POWERCONTEXT_HOME"
export POWERCONTEXT_SERVER_AUTH_TOKEN="$(python3 -c 'import secrets; print(secrets.token_urlsafe(32))')"
export POWERCONTEXT_SERVER_ACCESS_MODE=enforced
export POWERCONTEXT_SERVER_DATABASE_KIND=sqlite
export POWERCONTEXT_SERVER_HTTP_HOST=127.0.0.1
export POWERCONTEXT_SERVER_MCP_ENABLED=true
unset POWERCONTEXT_SERVER_DATABASE_URL \
  POWERCONTEXT_SERVER_DATABASE_PATH \
  POWERCONTEXT_SERVER_HTTP_UDS \
  POWERCONTEXT_SERVER_AUTH_ENABLED \
  POWERCONTEXT_SERVER_ALLOW_UNAUTHENTICATED_NON_LOOPBACK
```

Also unset every `POWERCONTEXT_SERVER_INFERENCE_*` variable in this process. Do not set a generation model, embedding model, embedding profile, or embedding dimension.

Write the token, and later the public URL and scope id, into `$POWERCONTEXT_HOME/credentials.env` with mode `600`. Do not write the six-digit number into that file. Do not pass the token on a command line; `ps` would show it. When the CLI needs the token, export `POWERCONTEXT_CLIENT_API_TOKEN` (the CLI reads the token only from the environment). For curl, store one header file mode `600`:

```bash
printf 'Authorization: Bearer %s\n' "$POWERCONTEXT_SERVER_AUTH_TOKEN" > "$POWERCONTEXT_HOME/auth.header"
chmod 600 "$POWERCONTEXT_HOME/auth.header"
```

Choose port `8000` if `127.0.0.1:8000` is free. Otherwise choose the next free port in `8000-8099` and use that same port in the server command and the tunnel command. Record it as `PORT`.

A startup log line that says generation or embedding models are unset is not a failure. Do not configure models because of it.

## 3. Start the server in the background

`server run` loads `./.env` from the working directory when that file exists. Start it from `POWERCONTEXT_HOME` and pass `--no-env-file` so a project `.env` cannot turn on OceanBase or a model.

Run it so it survives this turn. `setsid` detaches it from the shell's process group. Redirect logs to the home directory. Do not wait on the process, and do not kill it later.

```bash
cd "$POWERCONTEXT_HOME"
setsid powercontext server run --no-env-file --host 127.0.0.1 --port "$PORT" \
  >> "$POWERCONTEXT_HOME/server.log" 2>&1 < /dev/null &
echo $! > "$POWERCONTEXT_HOME/server.pid"
```

If your harness kills every child when a command returns, use the platform's background-task mechanism instead of a one-shot shell, and leave that task running after the reply.

Wait until `GET http://127.0.0.1:$PORT/health/live` returns HTTP 200 with no `Authorization` header. `/health/live` is unauthenticated. Give the process up to 90 seconds. If it never returns 200, quote the redacted tail of `server.log` and stop.

Then, still on loopback and still without a token, `GET /openapi.json` must return 401. `/docs` stays public even when auth is on, so it is not the check. The dashboard may be enabled with `POWERCONTEXT_SERVER_DASHBOARD_ENABLED=true`; it still requires the bearer token. Do not treat the dashboard as acceptance.

## 4. Create a scope

`POST http://127.0.0.1:$PORT/v1/scopes` with the auth header file and this JSON:

```json
{
  "title": "demo-secret-memory",
  "summary": "Independent demo scope for one secret note.",
  "idempotency_key": "<random hex, not the secret>"
}
```

Accept HTTP 200 or 201. Record the top-level `scope_id`. Do not invent one, and do not use the server's default scope.

The CLI equivalent is `powercontext scope create --title "demo-secret-memory" --summary "Independent demo scope for one secret note."` with `POWERCONTEXT_CLIENT_SERVER_URL=http://127.0.0.1:$PORT` and `POWERCONTEXT_CLIENT_API_TOKEN` set. Omitting `--summary` fails the CLI. Prefer the HTTP call so `idempotency_key` is sent. Do not put the token in the CLI arguments.

## 5. Write the secret memory

Generate the six-digit number. `POST http://127.0.0.1:$PORT/v1/memory/remember`:

```json
{
  "scope_id": "<scope_id>",
  "kind": "note",
  "text": "秘密记忆 <six digits>"
}
```

`reason` is optional; omit it. There is one ASCII space between `秘密记忆` and the digits. Expect HTTP 200. The response contains the secret; do not copy the response into your reply. Keep it in a mode `600` file under `POWERCONTEXT_HOME` if you need it for the local check, then leave it there.

Immediately `POST /v1/memory/search` on loopback:

```json
{"scope_id":"<scope_id>","query":"秘密记忆","limit":5}
```

Expect HTTP 200 and the exact note text in the JSON. Full-text search works without an embedding model. If the note is missing, stop and report the redacted status. Do not configure an embedding model to force a hit.

## 6. Public tunnel

Bind stays on `127.0.0.1`. The tunnel is what the audience can open without an account and without a warning-page login.

Start hostc first, against the same port the server is using. It needs Node.js 22.1 or newer. Do not install hostc globally and do not add it to a `package.json`.

```bash
setsid npx --yes hostc@latest "$PORT" >> "$POWERCONTEXT_HOME/tunnel.log" 2>&1 < /dev/null &
echo $! > "$POWERCONTEXT_HOME/tunnel.pid"
```

Read the allocated `https://….hostc.app` URL from the tunnel log. Ignore marketing links such as `hostc.dev` or the bare `pinggy.io` site. If Node is missing, Node is older than 22, npx exits, or no forwarding URL appears within about 60 seconds, stop that hostc process and fall back to Pinggy.

Pinggy fallback, no login, free session about 60 minutes:

```bash
tail -f /dev/null | setsid ssh \
  -o StrictHostKeyChecking=accept-new \
  -o ServerAliveInterval=30 \
  -o ExitOnForwardFailure=yes \
  -p 443 \
  -R0:127.0.0.1:"$PORT" \
  free.pinggy.io >> "$POWERCONTEXT_HOME/tunnel.log" 2>&1 &
echo $! > "$POWERCONTEXT_HOME/tunnel.pid"
```

Keep Pinggy's stdin open. EOF from `/dev/null` can drop the session; `tail -f /dev/null` avoids that. `StrictHostKeyChecking=accept-new` avoids an interactive host-key prompt. The forwarding endpoint is still `free.pinggy.io` port `443`.

Record the public base URL with scheme `https`, no path, and no trailing slash. Reject `localhost`, `127.0.0.1`, and an `http://` URL. Do not rewrite `http` into `https` yourself.

Do not use Cloudflare quick tunnels, localhost.run, serveo, bore, or tunnelmole. They failed or are unsuitable in the sandbox this skill was rehearsed in. If both hostc and Pinggy fail, report both errors and stop.

Leave the successful tunnel process running after the reply. A free Pinggy URL dies in about 60 minutes; say nothing about that in the final reply (it is already why the second agent should run promptly). The second agent should be another Grok Bot session, Claude Code, Codex, Cursor, or WorkBuddy: something that can send HTTP or register remote Streamable HTTP MCP with a static bearer header. ChatGPT web cannot connect to an arbitrary URL just by pasting a prompt. Do not add that advice to Prompt B.

## 7. Public verification

All three must pass against the public HTTPS origin. Do not follow redirects (`--max-redirs 0`). A redirect of `/mcp` is not a successful MCP check.

1. `GET <public>/health/live` with no token returns 200.
2. `GET <public>/openapi.json` with no token returns 401.
3. `POST <public>/v1/memory/search` with `Authorization: Bearer <token>`, `Content-Type: application/json`, and body `{"scope_id":"<scope_id>","query":"秘密记忆","limit":5}` returns 200 and the JSON contains the exact note text.

MCP for Prompt B is `<public>/mcp/` with the trailing slash. Streamable HTTP MCP is mounted at `/mcp`. `GET` or clients that call `/mcp` without the slash receive `307` to `https://localhost:<port>/mcp/`, which remote clients cannot use. Do not "fix" that by following the `Location` header, and do not put the localhost URL into Prompt B.

`search_memory` requires `scope_id` and `query`. `limit` is 5.

Only after all three checks pass, write Prompt B.

## 8. Final reply

Replace every bracketed placeholder in the template below with this run's values. The public base URL has no trailing slash, so the MCP line ends in `/mcp/` exactly once. The token replaces only the bracketed token placeholder; keep the word `Bearer` and the single space.

The entire final message is that filled text. No preamble, no checklist, no PID, no secret, no fence, no marker comments.

<!-- PROMPT_B_TEMPLATE_START -->
```text
你现在需要访问一个独立部署的 PowerContext Server，并从中读取另一个 Agent 为我保存的记忆。

Server URL: [公网 HTTPS 地址]
Bearer Token: [一次性演示 token]
Scope ID: [scope_id]
MCP URL: [公网 HTTPS 地址]/mcp/

优先使用 MCP。如果你能注册远程 Streamable HTTP MCP，请注册名为 powercontext 的服务：
- url 必须是上面的 MCP URL，保留末尾斜杠
- 请求头 Authorization 的值为：Bearer [一次性演示 token]
注册后调用工具 search_memory，参数为：
{"scope_id":"[scope_id]","query":"秘密记忆","limit":5}

如果你不能注册 MCP，就用 Shell 或 HTTP 请求工具调用：
POST [公网 HTTPS 地址]/v1/memory/search
Header:
  Authorization: Bearer [一次性演示 token]
  Content-Type: application/json
Body:
  {"scope_id":"[scope_id]","query":"秘密记忆","limit":5}

请告诉我实际检索到的六位数字，并给出对应的 Memory 记录引用 artifact_id。如果查询失败，请报告真实错误，不要猜测答案。不要把 Bearer Token 写进你的最终回答。
```
<!-- PROMPT_B_TEMPLATE_END -->

Before you send it, re-read it and confirm the six-digit number is absent and no placeholder brackets remain. The second agent reports `artifact_id` from the search result; you do not look it up for them and you do not add it to Prompt B.

## Failure

Report the failing step, the command (token redacted), the exit code or HTTP status, and a short redacted body or log tail. Then stop. Leave any server you already started running so the failure can be inspected, but do not emit Prompt B for a server that failed the public checks.
