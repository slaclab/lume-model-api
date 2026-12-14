"""Shared smoke test for a side image (accelerator, photon) built FROM lume-model-api-base.

The base image ships this file at /etc/lume-image/smoke_side.py, so each side repo's CI runs
the version that matches its base tag:

    docker run --rm <side-image> python /etc/lume-image/smoke_side.py

It checks the installed packages, then starts lume-model-api twice in the container, as an
eval pod and as a live pod on the synthetic source, and exercises both over HTTP. It needs no
test dependencies beyond the image: the standard library, plus lume-pva and p4p for the import
check.

Environment:
    LUME_MODELS             models to host (default `demo`, which needs only lume-base)
    SMOKE_STARTUP_TIMEOUT   seconds to wait for /healthz (default 300, for real models)
    SMOKE_OPENAPI           path to the openapi.json to compare against. Default: fetch it
                            from GitHub at the commit lume-model-api was installed from.

Exits non-zero on the first failed check.
"""

from __future__ import annotations

import importlib.metadata as md
import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from contextlib import contextmanager
from pathlib import Path

EVAL_PORT = 18001
LIVE_PORT = 18002
STARTUP_TIMEOUT_S = float(os.environ.get("SMOKE_STARTUP_TIMEOUT", "300"))
FRAME_TIMEOUT_S = 60.0
OPENAPI_URL = "https://raw.githubusercontent.com/slaclab/lume-model-api/{commit}/openapi.json"
# Installed by the DT's lume-pva Runner dependencies, never by a side image (lume-pva goes in
# with --no-deps). Either one showing up means a dependency pulled them back in.
FORBIDDEN = ("pcaspy", "pvua")


def passed(message: str) -> None:
    print(f"PASS: {message}", flush=True)


def failed(message: str) -> None:
    print(f"FAIL: {message}", flush=True)
    sys.exit(1)


def check(condition: bool, message: str) -> None:
    if not condition:
        failed(message)
    passed(message)


def http(method: str, url: str, body: dict | None = None) -> tuple[int, object]:
    data = json.dumps(body).encode() if body is not None else None
    request = urllib.request.Request(url, data=data, method=method)
    if data is not None:
        request.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            return response.status, json.loads(response.read() or b"null")
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read().decode(errors="replace")


def check_packages() -> None:
    for name in FORBIDDEN:
        try:
            md.version(name)
        except md.PackageNotFoundError:
            continue
        failed(f"{name} is installed")
    passed(f"{' and '.join(FORBIDDEN)} absent")

    result = subprocess.run(["bash", "/etc/lume-image/pip_check.sh"], capture_output=True, text=True)
    check(result.returncode == 0, result.stdout.strip())

    # The PVA sink imports lume-pva's handlers. With lume-pva installed --no-deps, this fails as
    # soon as an upstream change makes the package import pcaspy or pvua.
    import lume_pva.variables  # noqa: F401
    import p4p.server  # noqa: F401

    passed(f"lume_pva.variables imports (lume-pva {md.version('lume-pva')})")
    passed(f"lume-model-api {md.version('lume-model-api')}")


@contextmanager
def serve(role: str, port: int, extra_env: dict[str, str]):
    """Run uvicorn in the given role until the block exits, printing its log on failure."""
    env = {**os.environ, "LUME_ROLE": role, **extra_env}
    env.setdefault("LUME_MODELS", "demo")
    env.setdefault("LUME_POOL_WORKERS", "1")
    # A root path adds a `servers` entry to the schema, which the committed contract never has.
    env.pop("LUME_ROOT_PATH", None)
    log = tempfile.NamedTemporaryFile("w+", prefix=f"smoke-{role}-", suffix=".log", delete=False)
    process = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "lume_model_api.api.main:app",
         "--host", "127.0.0.1", "--port", str(port)],
        env=env, stdout=log, stderr=subprocess.STDOUT,
    )
    try:
        yield f"http://127.0.0.1:{port}", process
    except BaseException:
        log.seek(0)
        print(f"--- {role} log ---\n{log.read()}--- end {role} log ---", flush=True)
        raise
    finally:
        process.terminate()
        try:
            process.wait(timeout=30)
        except subprocess.TimeoutExpired:
            process.kill()
        log.close()
        os.unlink(log.name)


def wait_healthy(base: str, process: subprocess.Popen, role: str) -> list[str]:
    deadline = time.monotonic() + STARTUP_TIMEOUT_S
    while time.monotonic() < deadline:
        if process.poll() is not None:
            failed(f"{role} exited with code {process.returncode} before /healthz answered")
        try:
            status, body = http("GET", f"{base}/healthz")
        except (urllib.error.URLError, ConnectionError):
            status, body = None, None
        if status == 200:
            passed(f"{role} /healthz after {STARTUP_TIMEOUT_S - (deadline - time.monotonic()):.0f} s")
            return body["models"]
        time.sleep(1)
    failed(f"{role} /healthz not 200 within {STARTUP_TIMEOUT_S:.0f} s")


def first_output(base: str, model: str) -> str:
    status, config = http("GET", f"{base}/api/v1/models/{model}/config")
    check(status == 200 and bool(config["outputs"]), f"{model} config lists outputs")
    scalars = [o["id"] for o in config["outputs"] if o["kind"] == "scalar"]
    return (scalars or [config["outputs"][0]["id"]])[0]


def check_eval(base: str, models: list[str]) -> None:
    status, listed = http("GET", f"{base}/api/v1/models")
    check(status == 200 and sorted(m["name"] for m in listed) == sorted(models),
          f"eval lists {', '.join(models)}")
    for model in models:
        output = first_output(base, model)
        status, body = http("POST", f"{base}/api/v1/models/{model}/evaluate", {"outputs": [output]})
        check(status == 200 and output in body["outputs"], f"eval {model} evaluate returns {output}")
        status, _ = http("GET", f"{base}/api/v1/models/{model}/machine-snapshot")
        check(status == 503, f"eval {model} refuses machine-snapshot (503)")


def check_openapi(base: str) -> None:
    status, served = http("GET", f"{base}/openapi.json")
    check(status == 200, "eval serves /openapi.json")
    path = os.environ.get("SMOKE_OPENAPI")
    if path:
        committed, source = json.loads(Path(path).read_text()), path
    else:
        # Side images install lume-model-api from a git tag, so pip records the commit.
        direct_url = md.distribution("lume-model-api").read_text("direct_url.json")
        commit = json.loads(direct_url or "{}").get("vcs_info", {}).get("commit_id")
        if not commit:
            failed("lume-model-api was not installed from git, so set SMOKE_OPENAPI")
        source = OPENAPI_URL.format(commit=commit)
        with urllib.request.urlopen(source, timeout=60) as response:
            committed = json.loads(response.read())
    check(served == committed, f"served OpenAPI schema matches {source}")


def check_live(base: str, models: list[str]) -> None:
    for model in models:
        status, snapshot = http("GET", f"{base}/api/v1/models/{model}/machine-snapshot")
        check(status == 200 and bool(snapshot["inputs"]), f"live {model} machine-snapshot")
        output = first_output(base, model)
        frames = read_frames(f"{base}/api/v1/models/{model}/live/stream?outputs={output}", count=2)
        check(output in frames[-1]["outputs"] and frames[-1]["frame_index"] > frames[0]["frame_index"],
              f"live {model} streams frames {frames[0]['frame_index']} and {frames[-1]['frame_index']}")


def read_frames(url: str, count: int) -> list[dict]:
    """Read `count` frame events from an SSE stream. An error event fails the check."""
    frames, event = [], None
    deadline = time.monotonic() + FRAME_TIMEOUT_S
    with urllib.request.urlopen(url, timeout=FRAME_TIMEOUT_S) as response:
        for raw in response:
            line = raw.decode().rstrip("\r\n")
            if line.startswith("event:"):
                event = line.split(":", 1)[1].strip()
            elif line.startswith("data:") and event in ("frame", "error"):
                data = json.loads(line.split(":", 1)[1])
                if event == "error":
                    failed(f"live stream sent an error event: {data}")
                frames.append(data)
                if len(frames) == count:
                    return frames
            if time.monotonic() > deadline:
                break
    failed(f"fewer than {count} frames from {url} within {FRAME_TIMEOUT_S:.0f} s")


def main() -> None:
    check_packages()
    with serve("eval", EVAL_PORT, {}) as (base, process):
        models = wait_healthy(base, process, "eval")
        check_eval(base, models)
        check_openapi(base)
    with serve("live", LIVE_PORT, {"LUME_LIVE_SOURCE": "synthetic"}) as (base, process):
        models = wait_healthy(base, process, "live")
        check_live(base, models)
    print("side smoke test passed", flush=True)


if __name__ == "__main__":
    main()
