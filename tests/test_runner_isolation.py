"""From inside a real runner container: what it can reach, and what its environment holds (phase 2.5).

Needs Docker, the runner image for the code on disk (`uv run foundry build`) and the todo stack up
with its agent network (cd envs/todo && docker compose up -d); skipped otherwise. Each probe is a
container started the way control starts the runner (src/foundry/container.py), with node or env as
its command instead of the runner.

The host gateway (the Mac or the server, through which the app's published ports answer) is probed
and printed but not asserted: the agent network still has a way out until the model proxy closes it
(2.6), whose check makes it a must-fail. Run with `-s` to see it.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest
from dotenv import dotenv_values

from foundry import container
from foundry.attempt import RunnerError
from foundry.task import ROOT

ENV = "todo"

# TCP connect to each target, 3 s each: "open", or the error's code (ENOTFOUND: no such name here)
PROBE = r"""
const net = require('node:net')
const fs = require('node:fs')
const targets = JSON.parse(process.argv[1])
const gateway = () => {
  const row = fs.readFileSync('/proc/net/route', 'utf8').split('\n').slice(1)
    .map((line) => line.trim().split(/\s+/)).find((cols) => cols[1] === '00000000')
  return row ? Buffer.from(row[2], 'hex').reverse().join('.') : null
}
const probe = ([host, port]) => new Promise((resolve) => {
  const socket = net.connect({ host, port, timeout: 3000 })
  const done = (result) => { socket.destroy(); resolve([`${host}:${port}`, result]) }
  socket.on('connect', () => done('open'))
  socket.on('timeout', () => done('ETIMEDOUT'))
  socket.on('error', (err) => done(err.code || String(err)))
})
const list = targets.map(([host, port]) => [host === 'GATEWAY' ? gateway() : host, port])
Promise.all(list.map(probe)).then((results) => console.log(JSON.stringify(Object.fromEntries(results))))
"""


def _ready() -> str | None:
    """Why the probes cannot run here, or None when they can."""
    if shutil.which("docker") is None:
        return "no docker"
    if not (ROOT / "envs" / ENV / ".env").is_file():
        return f"no envs/{ENV}/.env"
    try:
        container.preflight(ENV)
    except RunnerError as err:
        return str(err)
    if container.image_id(container.image_tag()) is None:
        return "the runner image for this code is not built (uv run foundry build)"
    return None


pytestmark = pytest.mark.skipif(bool(_ready()), reason=_ready() or "")


def in_runner(tmp_path: Path, entrypoint: str, *args: str) -> str:
    """Runs one command in a runner container on the env's agent network; its stdout."""
    attempt = tmp_path / "probe"
    (attempt / "workspace").mkdir(parents=True)
    env = dict(os.environ) | {
        "FOUNDRY_RUNNER_IMAGE": container.image_tag(),
        "FOUNDRY_ATTEMPT_DIR": str(attempt),
        "FOUNDRY_WORKSPACE_DIR": str(attempt / "workspace"),
        "FOUNDRY_UID": str(os.getuid()),
        "FOUNDRY_GID": str(os.getgid()),
    }
    command = ["docker", "compose", *container.compose_files(ENV), "run", "--rm", "-T"]
    command += ["--no-deps", "--entrypoint", entrypoint, "runner", *args]
    proc = subprocess.run(
        command, check=False, capture_output=True, text=True, env=env, timeout=120
    )
    assert proc.returncode == 0, proc.stderr
    return proc.stdout


def probe(tmp_path: Path, targets: list[tuple[str, int]]) -> dict[str, str]:
    out = in_runner(tmp_path, "node", "-e", PROBE, json.dumps(targets))
    return json.loads(out.strip().splitlines()[-1])


def app_ip(service: str) -> str:
    """The service's address on the env's app network, to try it by address, not by name."""
    project = container.project_name(ENV)
    found = subprocess.run(
        ["docker", "compose", "-f", str(ROOT / "envs" / ENV / "compose.yaml"), "ps", "-q", service],
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()
    networks = json.loads(
        subprocess.run(
            ["docker", "inspect", "--format", "{{json .NetworkSettings.Networks}}", found],
            capture_output=True,
            text=True,
            check=True,
        ).stdout
    )
    return networks[f"{project}_app"]["IPAddress"]


def test_the_runner_reaches_mcp(tmp_path: Path) -> None:
    # without this the other probes could pass only because nothing works
    assert probe(tmp_path, [("mcp", 8000)]) == {"mcp:8000": "open"}


def test_the_backend_the_database_and_the_control_door_are_out_of_reach(tmp_path: Path) -> None:
    by_name = [("backend", 8080), ("db", 5432), ("control", 9000), ("frontend", 80)]
    by_address = [
        (app_ip(s), port) for s, port in [("backend", 8080), ("db", 5432), ("control", 9000)]
    ]
    results = probe(tmp_path, by_name + by_address)
    for name, port in by_name:
        assert results[f"{name}:{port}"] == "ENOTFOUND", (name, results)
    for address, port in by_address:
        assert results[f"{address}:{port}"] != "open", (address, results)


def test_the_runners_environment_holds_no_control_token(tmp_path: Path) -> None:
    token = dotenv_values(ROOT / "envs" / ENV / ".env").get("SIMS_CONTROL_TOKEN")
    assert token
    seen = in_runner(tmp_path, "env")
    assert "SIMS_CONTROL_TOKEN" not in seen and token not in seen
    assert "HOME=/tmp/home" in seen


def test_the_host_gateway_is_probed_and_printed(tmp_path: Path) -> None:
    """Not asserted until 2.6 (module docstring): the published ports, through the host."""
    values = dotenv_values(ROOT / "envs" / ENV / ".env")
    ports = [
        int(values[k] or 0)
        for k in values
        if k.startswith(f"{ENV.upper()}_") and k.endswith("_PORT")
    ]
    targets = [(host, port) for host in ("host.docker.internal", "GATEWAY") for port in ports]
    results = probe(tmp_path, targets)
    print("\nhost gateway from the runner (2.6 closes it):")
    for target, result in results.items():
        print(f"  {target:32} {result}")
    assert len(results) == len(targets)
