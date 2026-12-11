#!/usr/bin/env python3
"""Deploy one independent PowerContext demo server and print Prompt B.

The steps match SKILL.md. This file contains no live token, public URL,
scope id, or six-digit secret. stdout is only the filled Prompt B after
every check passes. Status and redacted errors go to stderr.

Run ``python3 scripts/deploy_demo.py --self-check`` to validate the Prompt B
template without deploying.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time
import urllib.parse
from pathlib import Path

PACKAGE = "powercontext[cli,server]==1.6.2"
VERSION_RE = re.compile(r"(?<![0-9])1\.6\.2(?![0-9])")
SIX_DIGIT_RE = re.compile(r"(?<!\d)\d{6}(?!\d)")
HTTPS_RE = re.compile(r"https://[^\s\"'<>]+")
DOC_HOSTS = {
    "pinggy.io",
    "www.pinggy.io",
    "dashboard.pinggy.io",
    "hostc.dev",
    "www.hostc.dev",
    "github.com",
    "www.github.com",
    "localhost",
    "127.0.0.1",
    "::1",
}
PLACEHOLDERS = (
    "[公网 HTTPS 地址]",
    "[一次性演示 token]",
    "[scope_id]",
)


class DemoError(Exception):
    """A real deployment failure. The message must already be redacted."""


def eprint(message: str) -> None:
    print(message, file=sys.stderr, flush=True)


def redact(text: str, secret: str = "", token: str = "") -> str:
    if secret:
        text = text.replace(secret, "******")
        text = text.replace(f"秘密记忆 {secret}", "秘密记忆 ******")
    if token:
        text = text.replace(token, "<token>")
    return text


def die(message: str, secret: str = "", token: str = "") -> None:
    raise DemoError(redact(message, secret, token))


def skill_path() -> Path:
    return Path(__file__).resolve().parents[1] / "SKILL.md"


def load_template() -> str:
    text = skill_path().read_text(encoding="utf-8")
    start = "<!-- PROMPT_B_TEMPLATE_START -->"
    end = "<!-- PROMPT_B_TEMPLATE_END -->"
    try:
        chunk = text.split(start, 1)[1].split(end, 1)[0]
    except IndexError as exc:
        die(f"SKILL.md is missing Prompt B markers: {exc}")
    match = re.search(r"```text\n(.*)\n```", chunk, re.S)
    if not match:
        die("SKILL.md is missing the Prompt B text fence")
    return match.group(1).strip("\n") + "\n"


def fill_template(template: str, public_url: str, token: str, scope_id: str) -> str:
    prompt = (
        template.replace("[公网 HTTPS 地址]", public_url)
        .replace("[一次性演示 token]", token)
        .replace("[scope_id]", scope_id)
    )
    return prompt


def self_check() -> int:
    template = load_template()
    missing = [item for item in PLACEHOLDERS if item not in template]
    if missing:
        die("Prompt B template is missing placeholders: " + ", ".join(missing))
    if SIX_DIGIT_RE.search(template):
        die("Prompt B template contains a six-digit number")
    sample_secret = "13" + "57" + "90"
    other_secret = "24" + "68" + "13"
    prompt = fill_template(
        template,
        "https://example.test",
        "sample-token",
        "scp_sample",
    )
    if any(item in prompt for item in PLACEHOLDERS):
        die("placeholder replacement left brackets behind")
    if sample_secret in prompt:
        die("sample secret leaked into Prompt B")
    if "https://example.test/mcp/" not in prompt:
        die("MCP URL was not formed with a trailing slash")
    if "https://example.test//mcp/" in prompt:
        die("MCP URL has a double slash")
    hostc_origin = "https://allocated.example.hostc.app"
    hostc_log = f"  {hostc_origin}  → http://localhost:3000\nhttps://hostc.dev/llms.txt\n"
    if choose_origin(hostc_log) != hostc_origin:
        die(f"hostc URL parse failed: {choose_origin(hostc_log)!r}")
    pinggy_origin = "https://allocated.example.free.pinggy.link"
    pinggy_log = f"https://dashboard.pinggy.io\n{pinggy_origin}\n"
    if choose_origin(pinggy_log) != pinggy_origin:
        die(f"Pinggy URL parse failed: {choose_origin(pinggy_log)!r}")
    if choose_origin("https://localhost:8000/mcp/\n") is not None:
        die("localhost URL was accepted as a public origin")
    ansi_log = f"\x1b[32m{hostc_origin}\x1b[0m\n"
    if choose_origin(ansi_log) != hostc_origin:
        die(f"ANSI URL parse failed: {choose_origin(ansi_log)!r}")
    escaped = json.dumps({"text": f"秘密记忆 {other_secret}"}).encode()
    if not note_visible(escaped, other_secret):
        die("unicode-escaped search JSON was not recognized")
    if note_visible(json.dumps({"text": f"秘密记忆 {sample_secret}"}).encode(), other_secret):
        die("search match ignored the generated number")
    eprint("self-check ok")
    return 0


def ensure_path() -> None:
    extra = [str(Path.home() / ".local" / "bin")]
    if shutil.which("uv"):
        try:
            completed = subprocess.run(
                ["uv", "tool", "dir", "--bin"],
                check=False,
                capture_output=True,
                text=True,
                timeout=30,
            )
            if completed.returncode == 0 and completed.stdout.strip():
                extra.append(completed.stdout.strip())
        except (OSError, subprocess.TimeoutExpired):
            pass
    os.environ["PATH"] = os.pathsep.join(extra + [os.environ.get("PATH", "")])


def powercontext_version() -> str:
    try:
        completed = subprocess.run(
            ["powercontext", "--version"],
            check=False,
            capture_output=True,
            text=True,
            timeout=60,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return f"<unavailable: {exc}>"
    return (completed.stdout or "") + (completed.stderr or "")


def install_powercontext() -> None:
    ensure_path()
    if VERSION_RE.search(powercontext_version()):
        eprint("powercontext 1.6.2 already installed")
        return
    if shutil.which("uv"):
        eprint("installing powercontext 1.6.2 with uv")
        cmd = ["uv", "tool", "install", "--force", PACKAGE]
    else:
        if sys.version_info < (3, 11):
            die(
                "PowerContext 1.6.2 needs Python 3.11+ or uv; "
                f"found Python {sys.version.split()[0]} and no uv"
            )
        eprint("installing powercontext 1.6.2 with pip")
        cmd = [sys.executable, "-m", "pip", "install", "--user", PACKAGE]
    completed = subprocess.run(cmd, check=False, text=True, timeout=600)
    ensure_path()
    version = powercontext_version()
    if completed.returncode != 0 or not VERSION_RE.search(version):
        die(
            "powercontext install did not yield 1.6.2 "
            f"(installer exit {completed.returncode}, version output: {version.strip()})"
        )
    eprint("powercontext 1.6.2 installed")


def pick_port() -> int:
    for port in range(8000, 8100):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            try:
                sock.bind(("127.0.0.1", port))
            except OSError:
                continue
            return port
    die("no free TCP port on 127.0.0.1 in 8000-8099")
    return 0


def server_env(home: Path, token: str, port: int) -> dict[str, str]:
    env = os.environ.copy()
    for key in list(env):
        if key.startswith("POWERCONTEXT_SERVER_INFERENCE_"):
            del env[key]
    for key in (
        "POWERCONTEXT_SERVER_DATABASE_URL",
        "POWERCONTEXT_SERVER_DATABASE_PATH",
        "POWERCONTEXT_SERVER_HTTP_UDS",
        "POWERCONTEXT_SERVER_HTTP_UDS_EXTERNAL_SCHEME",
        "POWERCONTEXT_SERVER_AUTH_ENABLED",
        "POWERCONTEXT_SERVER_ALLOW_UNAUTHENTICATED_NON_LOOPBACK",
    ):
        env.pop(key, None)
    env.update(
        {
            "POWERCONTEXT_HOME": str(home),
            "POWERCONTEXT_SERVER_DATABASE_KIND": "sqlite",
            "POWERCONTEXT_SERVER_ACCESS_MODE": "enforced",
            "POWERCONTEXT_SERVER_AUTH_TOKEN": token,
            "POWERCONTEXT_SERVER_HTTP_HOST": "127.0.0.1",
            "POWERCONTEXT_SERVER_HTTP_PORT": str(port),
            "POWERCONTEXT_SERVER_MCP_ENABLED": "true",
            "POWERCONTEXT_SERVER_DASHBOARD_ENABLED": "false",
        }
    )
    return env


def spawn(
    cmd: list[str],
    *,
    cwd: Path,
    env: dict[str, str] | None,
    log_path: Path,
    stdin: int | None,
) -> subprocess.Popen[bytes]:
    log_handle = open(log_path, "ab", buffering=0)  # noqa: SIM115
    return subprocess.Popen(
        cmd,
        cwd=cwd,
        env=env,
        stdin=stdin if stdin is not None else subprocess.DEVNULL,
        stdout=log_handle,
        stderr=subprocess.STDOUT,
        start_new_session=True,
    )


def curl(
    url: str,
    *,
    method: str = "GET",
    body: bytes | None = None,
    header_file: Path | None = None,
    timeout: int = 30,
    secret: str = "",
    token: str = "",
) -> tuple[int, bytes]:
    if shutil.which("curl") is None:
        die("curl is not installed")
    with tempfile.TemporaryDirectory(prefix="pc-curl-") as tmp:
        tmp_path = Path(tmp)
        os.chmod(tmp_path, 0o700)
        body_out = tmp_path / "body"
        cmd = [
            "curl",
            "--silent",
            "--show-error",
            "--max-time",
            str(timeout),
            "--max-redirs",
            "0",
            "--output",
            str(body_out),
            "--write-out",
            "%{http_code}",
            "--request",
            method,
        ]
        if header_file is not None:
            cmd.extend(["--header", f"@{header_file}"])
        if body is not None:
            body_file = tmp_path / "request.json"
            body_file.write_bytes(body)
            os.chmod(body_file, 0o600)
            cmd.extend(
                [
                    "--header",
                    "Content-Type: application/json",
                    "--data-binary",
                    f"@{body_file}",
                ]
            )
        cmd.append(url)
        try:
            completed = subprocess.run(
                cmd,
                check=False,
                capture_output=True,
                timeout=timeout + 5,
            )
        except subprocess.TimeoutExpired as exc:
            die(f"curl timed out for {method} {url}: {exc}", secret, token)
        status_text = completed.stdout.decode("ascii", "replace").strip()
        error_text = completed.stderr.decode("utf-8", "replace").strip()
        if not status_text.isdigit():
            die(
                f"curl failed for {method} {url} (exit {completed.returncode}): {error_text or status_text}",
                secret,
                token,
            )
        if status_text == "000":
            die(
                f"curl transport error for {method} {url} (exit {completed.returncode}): {error_text or 'connection failed'}",
                secret,
                token,
            )
        payload = body_out.read_bytes() if body_out.exists() else b""
        return int(status_text), payload


def wait_local_health(port: int, log_path: Path, proc: subprocess.Popen[bytes], token: str) -> None:
    deadline = time.monotonic() + 90
    last = "no response"
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            die(
                f"powercontext server exited {proc.returncode} before /health/live. log: {tail_text(log_path)}",
                token=token,
            )
        try:
            status, _ = curl(f"http://127.0.0.1:{port}/health/live", timeout=3, token=token)
            last = str(status)
            if status == 200:
                eprint("local /health/live 200")
                return
        except DemoError as exc:
            last = str(exc)
        time.sleep(1)
    die(
        f"local /health/live did not return 200 within 90s (last: {last}). log: {tail_text(log_path)}",
        token=token,
    )


def tail_text(path: Path, limit: int = 40) -> str:
    if not path.exists():
        return "<missing log>"
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    return "\n".join(lines[-limit:])


def expect_status(
    status: int,
    allowed: set[int],
    *,
    what: str,
    payload: bytes,
    secret: str = "",
    token: str = "",
) -> None:
    if status not in allowed:
        body = payload.decode("utf-8", "replace")[:800]
        die(f"{what} returned HTTP {status}: {body}", secret, token)


def create_scope(port: int, header_file: Path, idempotency_key: str, token: str) -> str:
    body = json.dumps(
        {
            "title": "demo-secret-memory",
            "summary": "Independent demo scope for one secret note.",
            "idempotency_key": idempotency_key,
        }
    ).encode()
    status, payload = curl(
        f"http://127.0.0.1:{port}/v1/scopes",
        method="POST",
        body=body,
        header_file=header_file,
        token=token,
    )
    expect_status(status, {200, 201}, what="POST /v1/scopes", payload=payload, token=token)
    try:
        data = json.loads(payload.decode("utf-8"))
        scope_id = data["scope_id"]
    except (UnicodeError, json.JSONDecodeError, KeyError, TypeError) as exc:
        die(f"POST /v1/scopes did not return scope_id ({exc})", token=token)
    if not isinstance(scope_id, str) or re.fullmatch(r"[A-Za-z0-9_-]+", scope_id) is None:
        die("POST /v1/scopes returned an unusable scope_id", token=token)
    eprint("scope created")
    return scope_id


def remember(port: int, header_file: Path, scope_id: str, secret: str, token: str) -> None:
    body = json.dumps(
        {
            "scope_id": scope_id,
            "kind": "note",
            "text": f"秘密记忆 {secret}",
        },
        ensure_ascii=False,
    ).encode()
    status, payload = curl(
        f"http://127.0.0.1:{port}/v1/memory/remember",
        method="POST",
        body=body,
        header_file=header_file,
        secret=secret,
        token=token,
    )
    expect_status(
        status,
        {200},
        what="POST /v1/memory/remember",
        payload=payload,
        secret=secret,
        token=token,
    )
    eprint("memory stored")


def search(url: str, header_file: Path, scope_id: str, secret: str, token: str) -> None:
    body = json.dumps(
        {"scope_id": scope_id, "query": "秘密记忆", "limit": 5},
        ensure_ascii=False,
    ).encode()
    status, payload = curl(
        url,
        method="POST",
        body=body,
        header_file=header_file,
        timeout=40,
        secret=secret,
        token=token,
    )
    expect_status(status, {200}, what=f"POST {url}", payload=payload, secret=secret, token=token)
    if not note_visible(payload, secret):
        die(f"search at {url} did not contain the stored note", secret, token)


def note_visible(payload: bytes, secret: str) -> bool:
    note = f"秘密记忆 {secret}"
    text = payload.decode("utf-8", "replace")
    if note in text:
        return True
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        return False
    return contains_note(data, note)


def contains_note(value: object, note: str) -> bool:
    if isinstance(value, str):
        return note in value
    if isinstance(value, dict):
        return any(contains_note(item, note) for item in value.values())
    if isinstance(value, list):
        return any(contains_note(item, note) for item in value)
    return False


def node_major() -> int | None:
    if shutil.which("node") is None:
        return None
    try:
        completed = subprocess.run(
            ["node", "--version"],
            check=False,
            capture_output=True,
            text=True,
            timeout=20,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    match = re.search(r"v?(\d+)", completed.stdout.strip())
    return int(match.group(1)) if match else None


def stop_process(proc: subprocess.Popen[bytes]) -> None:
    if proc.poll() is not None:
        return
    try:
        os.killpg(proc.pid, signal.SIGTERM)
    except ProcessLookupError:
        return
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline and proc.poll() is None:
        time.sleep(0.2)
    if proc.poll() is None:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except ProcessLookupError:
            return


def https_candidates(log_text: str) -> list[str]:
    found: list[str] = []
    for raw in HTTPS_RE.findall(log_text):
        url = re.sub(r"\x1b\[[0-9;]*[A-Za-z]", "", raw).rstrip(").,]}>\"'")
        parsed = urllib.parse.urlparse(url)
        host = (parsed.hostname or "").lower()
        if parsed.scheme != "https" or not host or host in DOC_HOSTS:
            continue
        if host.endswith(".localhost"):
            continue
        origin = f"https://{parsed.netloc}"
        if origin not in found:
            found.append(origin)
    return found


def rank_origin(origin: str) -> int:
    host = (urllib.parse.urlparse(origin).hostname or "").lower()
    if host.endswith(".hostc.app"):
        return 0
    if "pinggy" in host:
        return 1
    return 5


def choose_origin(log_text: str) -> str | None:
    candidates = https_candidates(log_text)
    if not candidates:
        return None
    best = min(rank_origin(item) for item in candidates)
    if best >= 5:
        return None
    ranked = [item for item in candidates if rank_origin(item) == best]
    return ranked[-1]


def wait_for_origin(log_path: Path, proc: subprocess.Popen[bytes], timeout: int) -> str | None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        origin = choose_origin(tail_text(log_path, limit=200))
        if origin:
            return origin
        if proc.poll() is not None:
            return None
        time.sleep(0.5)
    return None


def start_hostc(home: Path, port: int) -> tuple[subprocess.Popen[bytes] | None, str | None, str]:
    major = node_major()
    if major is None:
        return None, None, "node is not installed"
    if major < 22:
        return None, None, f"node v{major} is older than 22"
    if shutil.which("npx") is None:
        return None, None, "npx is not installed"
    log_path = home / "hostc.log"
    eprint("starting hostc")
    proc = spawn(
        ["npx", "--yes", "hostc@latest", str(port)],
        cwd=home,
        env=os.environ.copy(),
        log_path=log_path,
        stdin=subprocess.DEVNULL,
    )
    origin = wait_for_origin(log_path, proc, 60)
    if origin:
        eprint("hostc tunnel is up")
        return proc, origin, ""
    reason = f"hostc did not print a forwarding URL (exit {proc.poll()}). log: {tail_text(log_path)}"
    stop_process(proc)
    return None, None, reason


def start_pinggy(home: Path, port: int) -> tuple[subprocess.Popen[bytes], str]:
    if shutil.which("ssh") is None:
        die("ssh is not installed, so the Pinggy fallback cannot start")
    log_path = home / "pinggy.log"
    eprint("starting Pinggy")
    # stdin stays a live pipe so EOF does not tear the free session down.
    read_fd, write_fd = os.pipe()
    os.set_inheritable(read_fd, True)
    proc = spawn(
        [
            "ssh",
            "-o",
            "StrictHostKeyChecking=accept-new",
            "-o",
            "ServerAliveInterval=30",
            "-o",
            "ExitOnForwardFailure=yes",
            "-p",
            "443",
            "-R",
            f"0:127.0.0.1:{port}",
            "free.pinggy.io",
        ],
        cwd=home,
        env=os.environ.copy(),
        log_path=log_path,
        stdin=read_fd,
    )
    os.close(read_fd)
    # Hold the write end in the child that outlives this function via proc.stdin.
    hold = os.fdopen(write_fd, "wb", buffering=0)
    proc.stdin = hold  # type: ignore[assignment]
    origin = wait_for_origin(log_path, proc, 40)
    if not origin:
        detail = tail_text(log_path)
        stop_process(proc)
        hold.close()
        die(f"Pinggy did not print an HTTPS forwarding URL. log: {detail}")
    eprint("Pinggy tunnel is up")
    return proc, origin


def public_checks(origin: str, header_file: Path, scope_id: str, secret: str, token: str) -> None:
    deadline = time.monotonic() + 40
    last = "no response"
    while time.monotonic() < deadline:
        try:
            status, _ = curl(f"{origin}/health/live", timeout=15, secret=secret, token=token)
        except DemoError as exc:
            last = str(exc)
            time.sleep(2)
            continue
        last = str(status)
        if status == 200:
            break
        time.sleep(2)
    else:
        die(f"public /health/live did not return 200 (last: {last})", secret, token)
    eprint("public /health/live 200")

    status, payload = curl(f"{origin}/openapi.json", timeout=20, secret=secret, token=token)
    expect_status(status, {401}, what="public GET /openapi.json without a token", payload=payload, secret=secret, token=token)
    eprint("public /openapi.json 401")

    search(f"{origin}/v1/memory/search", header_file, scope_id, secret, token)
    eprint("public memory search found the note")


def write_credentials(
    home: Path,
    *,
    origin: str,
    token: str,
    scope_id: str,
    port: int,
    server_pid: int,
    tunnel_pid: int,
) -> None:
    path = home / "credentials.env"
    path.write_text(
        "\n".join(
            [
                f"PUBLIC_URL={origin}",
                f"MCP_URL={origin}/mcp/",
                f"SCOPE_ID={scope_id}",
                f"AUTH_TOKEN={token}",
                f"PORT={port}",
                f"POWERCONTEXT_HOME={home}",
                f"SERVER_PID={server_pid}",
                f"TUNNEL_PID={tunnel_pid}",
                "",
            ]
        ),
        encoding="utf-8",
    )
    os.chmod(path, 0o600)


def keep_alive(procs: list[subprocess.Popen[bytes]], home: Path) -> None:
    """Leave the server and tunnel running after the parent prints Prompt B."""
    pid = os.fork()
    if pid > 0:
        os.waitpid(pid, 0)
        return
    os.setsid()
    second = os.fork()
    if second > 0:
        os._exit(0)
    signal.signal(signal.SIGHUP, signal.SIG_IGN)
    log_handle = open(home / "supervisor.log", "a", encoding="utf-8")  # noqa: SIM115
    sys.stdout = log_handle
    sys.stderr = log_handle
    while True:
        if any(proc.poll() is None for proc in procs):
            time.sleep(15)
            continue
        print("server and tunnel have both exited", flush=True)
        break
    os._exit(0)


def deploy() -> str:
    if os.name != "posix":
        die("this demo script supports Linux and macOS sandboxes")
    os.umask(0o077)
    if shutil.which("curl") is None:
        die("curl is not installed")
    install_powercontext()

    home = Path(tempfile.mkdtemp(prefix="powercontext-demo."))
    os.chmod(home, 0o700)
    token = __import__("secrets").token_urlsafe(32)
    secret = str(__import__("secrets").randbelow(900000) + 100000)
    idempotency_key = __import__("secrets").token_hex(16)
    if not secret.isdigit() or len(secret) != 6:
        die("generated value was not six digits")
    port = pick_port()
    eprint(f"using 127.0.0.1:{port}")
    eprint(f"POWERCONTEXT_HOME={home}")

    header_file = home / "auth.header"
    header_file.write_text(f"Authorization: Bearer {token}\n", encoding="utf-8")
    os.chmod(header_file, 0o600)

    server_log = home / "server.log"
    server = spawn(
        [
            "powercontext",
            "server",
            "run",
            "--no-env-file",
            "--host",
            "127.0.0.1",
            "--port",
            str(port),
        ],
        cwd=home,
        env=server_env(home, token, port),
        log_path=server_log,
        stdin=subprocess.DEVNULL,
    )
    (home / "server.pid").write_text(str(server.pid), encoding="utf-8")
    try:
        wait_local_health(port, server_log, server, token)
        status, payload = curl(f"http://127.0.0.1:{port}/openapi.json", token=token)
        expect_status(
            status,
            {401},
            what="local GET /openapi.json without a token",
            payload=payload,
            token=token,
        )
        eprint("local /openapi.json 401")
        scope_id = create_scope(port, header_file, idempotency_key, token)
        remember(port, header_file, scope_id, secret, token)
        search(
            f"http://127.0.0.1:{port}/v1/memory/search",
            header_file,
            scope_id,
            secret,
            token,
        )
        eprint("local memory search found the note")

        tunnel, origin, hostc_error = start_hostc(home, port)
        if origin is None or tunnel is None:
            eprint(redact(f"hostc unavailable: {hostc_error}", secret, token))
            tunnel, origin = start_pinggy(home, port)
        (home / "tunnel.pid").write_text(str(tunnel.pid), encoding="utf-8")
        public_checks(origin, header_file, scope_id, secret, token)

        prompt = fill_template(load_template(), origin, token, scope_id)
        if secret in prompt or any(item in prompt for item in PLACEHOLDERS):
            die("refusing to print Prompt B because it is incomplete or contains the secret", secret, token)
        if f"{origin}/mcp/" not in prompt:
            die("Prompt B is missing the public MCP URL", secret, token)

        prompt_path = home / "prompt-b.txt"
        prompt_path.write_text(prompt, encoding="utf-8")
        os.chmod(prompt_path, 0o600)
        write_credentials(
            home,
            origin=origin,
            token=token,
            scope_id=scope_id,
            port=port,
            server_pid=server.pid,
            tunnel_pid=tunnel.pid,
        )
        keep_alive([server, tunnel], home)
        eprint("checks passed; server and tunnel are still running")
        return prompt
    except Exception:
        # Leave the server and any live tunnel running for inspection.
        raise


def main() -> int:
    try:
        if "--self-check" in sys.argv:
            return self_check()
        prompt = deploy()
    except DemoError as exc:
        eprint(str(exc))
        return 1
    except Exception as exc:  # noqa: BLE001
        eprint(redact(f"unexpected error: {type(exc).__name__}: {exc}"))
        return 1
    sys.stdout.write(prompt)
    sys.stdout.flush()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
