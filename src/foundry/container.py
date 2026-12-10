"""The runner in a container (phase 2.5): its image, and starting it on the env's agent network.

    image_tag()        sims-foundry-runner:<harness commit>-<runner code hash>[-d<harness changes>]
    ensure_image(tag)  the image's id, built first when no image has the tag
    use_image(tag)     the image's id, never built (`foundry run --image`, as a batch runs it)
    preflight(env)     Docker answers and the env's mcp is on its agent network (else: refused, exit 1)
    ContainerRunner    a StartRunner (src/foundry/attempt.py): `docker compose run` of the runner,
                       after the attempt's model proxy for a remote model

The image (foundry/runner/Dockerfile) holds the harness with its Linux dependencies and the runner
code. Its tag names what went in, so an attempt's log says which code ran: a change to the runner, its
Dockerfile, .nvmrc or config/runner.json gives a new tag, and so does a change in the harness checkout
(the build copies the working tree, not the pinned commit). A missing tag is built; Docker's cache
makes a runner-only change a rebuild of the last layer.

The runner joins only the env's agent network (envs/<env>/compose.yaml), where the one other service
is mcp; the app network with the backend, the database and the control door is not reachable from
it. Its service is defined in foundry/runner/compose.yaml, merged with the env's own file, so the
env's files do not know about the runner. That file uses no relative path: with several `-f` files,
paths resolve from the first file's folder. Everything it needs comes in FOUNDRY_* variables.

The runner's environment holds the harness's QVAC_* settings, nothing else: no control token and,
since 2.6, no model key. For a remote model control first starts the attempt's model proxy
(foundry/runner/model-proxy.ts, the `model-proxy` service, from the same image), named
foundry-proxy-<attempt> and so reachable by that name on the agent network; it alone gets the key,
adds it to the runner's requests and sends them to Bitdeer. It is removed when the runner is done,
however it ended, and so is the runner's container (phase 3.1: stop before verify). The agent network keeps its way out to the internet (owner, 2026-12-09).

Variables are named with `-e NAME` and their values passed in the compose process's environment, so
no value shows on a command line. The env's .env, which holds the control token, only fills in the
env's own compose file.
"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from dotenv import dotenv_values

from foundry.attempt import RunnerError, RunnerExit, container_name, proxy_name
from foundry.provenance import HARNESS_DIR, _git, files_hash, git_pin
from foundry.task import ROOT

IMAGE_NAME = "sims-foundry-runner"
DOCKERFILE = "foundry/runner/Dockerfile"
RUNNER_COMPOSE = "foundry/runner/compose.yaml"
# what the image's tag covers, besides the harness (Dockerfile.dockerignore lets these through)
IMAGE_CODE = ["foundry/runner", ".nvmrc", "config/runner.json"]
# where the attempt's folder is mounted in the runner, and so where its spec is
ATTEMPT_MOUNT = "/attempt"
AGENT_NETWORK = "agent"
PROXY_SERVICE = "model-proxy"
# how long the model proxy may take to answer its healthcheck before the attempt is INFRA
PROXY_WAIT_S = 30.0


@dataclass(frozen=True)
class Image:
    tag: str
    # Docker's sha256 of the image: what ran, exactly, whatever the tag says
    id: str


def image_tag(root: Path = ROOT, harness: Path = HARNESS_DIR) -> str:
    """The runner image's tag for the code on disk now (module docstring)."""
    pin = git_pin(harness)
    commit = (pin["commit"] or "unknown")[:12]
    code = (files_hash(IMAGE_CODE, root) or "sha256:unknown").removeprefix("sha256:")[:12]
    tag = f"{IMAGE_NAME}:{commit}-{code}"
    if pin["dirty"]:
        tag += f"-d{harness_changes_hash(harness)[:8]}"
    return tag


def harness_changes_hash(harness: Path = HARNESS_DIR) -> str:
    """sha256 over the harness checkout's local changes: what differs from its commit."""
    digest = hashlib.sha256()
    try:
        digest.update(_git(harness, "status", "--porcelain").encode())
        digest.update(_git(harness, "diff", "HEAD", "--binary").encode())
        untracked = _git(harness, "ls-files", "-z", "--others", "--exclude-standard")
    except (OSError, subprocess.CalledProcessError):
        return "unknown"
    for name in sorted(p for p in untracked.split("\0") if p):
        file = harness / name
        if file.is_file():
            digest.update(name.encode() + b"\0" + file.read_bytes() + b"\0")
    return digest.hexdigest()


def image_id(tag: str) -> str | None:
    """The image's id, or None when no image has this tag."""
    proc = subprocess.run(
        ["docker", "image", "inspect", "--format", "{{.Id}}", tag],
        capture_output=True,
        text=True,
        check=False,
    )
    return proc.stdout.strip() if proc.returncode == 0 and proc.stdout.strip() else None


def build_image(tag: str, root: Path = ROOT) -> None:
    """`docker build`, its output to the terminal; a failed build is a RunnerError."""
    try:
        proc = subprocess.run(
            ["docker", "build", "-f", DOCKERFILE, "-t", tag, "."], cwd=root, check=False
        )
    except OSError as err:
        raise RunnerError(f"cannot run docker: {err}") from err
    if proc.returncode != 0:
        raise RunnerError(f"the runner image did not build (docker build exit {proc.returncode})")


def ensure_image(tag: str | None = None, root: Path = ROOT, say=print) -> Image:
    """The image for the code on disk, built first when missing."""
    tag = tag or image_tag(root)
    found = image_id(tag)
    if found is None:
        say(f"building the runner image {tag} (the first build takes a few minutes)")
        build_image(tag, root)
        found = image_id(tag)
        if found is None:
            raise RunnerError(f"the runner image {tag} was built but cannot be found")
    return Image(tag, found)


def use_image(tag: str) -> Image:
    """An image that exists already, never built: the one a batch built once for all its attempts
    (src/foundry/batch.py), so a code change during the batch does not change what runs."""
    found = image_id(tag)
    if found is None:
        raise RunnerError(f"no runner image {tag} (it is built by the batch, or by `foundry build`)")
    return Image(tag, found)


def compose_files(env: str, root: Path = ROOT, project: str | None = None) -> list[str]:
    """The stack's project (default: the env's own) and the env's file merged with the runner's."""
    return [
        "-p",
        project or project_name(env, root),
        "-f",
        str(root / "envs" / env / "compose.yaml"),
        "-f",
        str(root / RUNNER_COMPOSE),
    ]


def project_name(env: str, root: Path = ROOT) -> str:
    """The env's Compose project, as `docker compose` picks it from envs/<env>/.env."""
    values = dotenv_values(root / "envs" / env / ".env")
    return (values.get("COMPOSE_PROJECT_NAME") or env).strip()


def preflight(env: str, root: Path = ROOT, project: str | None = None) -> None:
    """Docker answers, and the stack's mcp container is on its agent network.

    `project`: a pooled stack (src/foundry/stacks.py); None: the env's own stack. A stack started
    before the env's compose file had the agent network is not on it: restart it.
    """
    own = project is None
    project = project or project_name(env, root)
    restart = (
        f"cd envs/{env} && docker compose up -d" if own else f"uv run foundry stack up {env} -n N"
    )
    try:
        proc = subprocess.run(
            [
                "docker",
                "compose",
                "-p",
                project,
                "-f",
                str(root / "envs" / env / "compose.yaml"),
                "ps",
                "-q",
                "mcp",
            ],
            capture_output=True,
            text=True,
            check=False,
        )
    except OSError as err:
        raise RunnerError(f"cannot run docker: {err}") from err
    if proc.returncode != 0:
        raise RunnerError(f"docker compose failed: {proc.stderr.strip()[:300]}")
    container = proc.stdout.strip()
    if not container:
        raise RunnerError(f"the {project} stack is not running ({restart})")
    inspect = subprocess.run(
        ["docker", "inspect", "--format", "{{json .NetworkSettings.Networks}}", container],
        capture_output=True,
        text=True,
        check=False,
    )
    networks = json.loads(inspect.stdout or "{}") if inspect.returncode == 0 else {}
    agent = f"{project}_{AGENT_NETWORK}"
    if agent not in networks:
        raise RunnerError(
            f"the {project} stack's mcp is not on the {agent} network: it was started before the "
            f"network existed ({restart})"
        )


def _container(spec: Path) -> str:
    # the attempt's folder is named by its id
    return container_name(spec.parent.name)


def compose_proxy_command(
    env: str, spec: Path, names: list[str], root: Path = ROOT, project: str | None = None
) -> list[str]:
    """`docker compose run -d` of the model proxy; `names` are the model keys, by name only.

    Not --rm: when it fails to start, its output says why; control removes it either way.
    """
    command = ["docker", "compose", *compose_files(env, root, project), "run", "-d", "--no-deps"]
    command += ["--name", proxy_name(spec.parent.name)]
    for name in names:
        command += ["-e", name]
    return [*command, PROXY_SERVICE]


def compose_run_command(
    env: str, spec: Path, names: list[str], root: Path = ROOT, project: str | None = None
) -> list[str]:
    """`docker compose run` of the runner; `names` are the variables it gets, by name only."""
    command = ["docker", "compose", *compose_files(env, root, project)]
    command += ["run", "--rm", "-T", "--no-deps"]
    command += ["--name", _container(spec)]
    for name in names:
        command += ["-e", name]
    return [*command, "runner", f"{ATTEMPT_MOUNT}/{spec.name}"]


def _compose_env(runner_values: dict[str, str], **foundry: str) -> dict[str, str]:
    """The compose process's environment: this shell's, the runner's values, the FOUNDRY_* inputs.

    The env's own .env is read by compose itself, for the env's file only.
    """
    out = dict(os.environ)
    out.update(runner_values)
    out.update({f"FOUNDRY_{key.upper()}": value for key, value in foundry.items()})
    return out


@dataclass(frozen=True)
class ContainerRunner:
    """Starts the runner as a container of the stack's project, on its agent network only.

    However the runner ends (exit, failure, timeout, Ctrl-C, a compose client that died), its
    container and the model proxy are removed by name before this returns, so nothing of the attempt
    can still write when control runs verify, or during the next attempt on the stack. A container
    that cannot be removed is an infra reason.
    """

    env: str
    image: str
    root: Path = ROOT
    proxy_wait_s: float = PROXY_WAIT_S
    # the stack's Compose project (src/foundry/stacks.py); None: the env's own stack
    project: str | None = None

    def __call__(
        self,
        spec: Path,
        env: dict[str, str],
        timeout: float,
        *,
        proxy: dict[str, str] | None = None,
    ) -> RunnerExit:
        started = time.monotonic()

        def done(code: int | None, reason: str | None) -> RunnerExit:
            return RunnerExit(code, reason, int((time.monotonic() - started) * 1000))

        attempt_dir = spec.parent.resolve()
        workspace = attempt_dir / "workspace"
        workspace.mkdir(exist_ok=True)
        # every service of the runner's compose file needs these to parse, the proxy's too
        foundry = {
            "runner_image": self.image,
            "attempt_dir": str(attempt_dir),
            "workspace_dir": str(workspace),
            "uid": str(os.getuid()),
            "gid": str(os.getgid()),
        }
        result = done(None, "runner did not start")
        left: list[str] = []
        try:
            result = self._run(spec, env, timeout, proxy, foundry, done)
        except KeyboardInterrupt:
            result = done(None, "runner stopped by Ctrl-C")
        finally:
            # every exit path: stop before verify (class docstring)
            left = [
                p
                for p in (self.stop(spec), self.stop_proxy(spec) if proxy is not None else None)
                if p
            ]
        if left:
            problem = "could not be removed before verify: " + "; ".join(left)
            reason = f"{result.reason}; {problem}" if result.reason else problem
            return RunnerExit(result.exit_code, reason, result.duration_ms)
        return result

    def _run(
        self,
        spec: Path,
        env: dict[str, str],
        timeout: float,
        proxy: dict[str, str] | None,
        foundry: dict[str, str],
        done: Callable[[int | None, str | None], RunnerExit],
    ) -> RunnerExit:
        if proxy is not None:
            problem = self.start_proxy(spec, proxy, foundry)
            if problem:
                return done(None, problem)
        command = compose_run_command(self.env, spec, sorted(env), self.root, self.project)
        try:
            proc = subprocess.run(
                command, check=False, env=_compose_env(env, **foundry), timeout=timeout
            )
        except subprocess.TimeoutExpired:
            return done(None, f"runner timed out after {timeout:.0f} s and was stopped")
        except OSError as err:
            return done(None, f"runner did not start: {err}")
        return done(proc.returncode, None)

    def start_proxy(self, spec: Path, keys: dict[str, str], foundry: dict[str, str]) -> str | None:
        """Starts the attempt's model proxy and waits for its healthcheck: None, or why it did not start."""
        name = proxy_name(spec.parent.name)
        command = compose_proxy_command(self.env, spec, sorted(keys), self.root, self.project)
        try:
            proc = subprocess.run(
                command,
                check=False,
                capture_output=True,
                text=True,
                env=_compose_env(keys, **foundry),
            )
        except OSError as err:
            return f"model proxy did not start: {err}"
        if proc.returncode != 0:
            return f"model proxy did not start: {proc.stderr.strip()[-300:]}"
        deadline = time.monotonic() + self.proxy_wait_s
        while True:
            state = _health(name)
            if state == "healthy":
                return None
            if state in ("exited", "dead", "unhealthy", None):
                return f"model proxy did not start ({state or 'gone'}): {_last_output(name)}"
            if time.monotonic() >= deadline:
                return (
                    f"model proxy did not start (not healthy after {self.proxy_wait_s:.0f} s): "
                    f"{_last_output(name)}"
                )
            time.sleep(0.25)

    def stop(self, spec: Path) -> str | None:
        """Stopping the compose client does not stop the container: remove it by name.

        None when it is gone (or never ran), else why it could not be removed."""
        return _remove(_container(spec))

    def stop_proxy(self, spec: Path) -> str | None:
        return _remove(proxy_name(spec.parent.name))


def _remove(name: str) -> str | None:
    """`docker rm -f`: exit 0 also when there was no such container. None, or the failure."""
    try:
        proc = subprocess.run(
            ["docker", "rm", "-f", name], capture_output=True, text=True, check=False
        )
    except OSError as err:
        return f"{name}: {err}"
    if proc.returncode != 0:
        return f"{name}: {(proc.stderr or proc.stdout or '').strip()[-200:] or proc.returncode}"
    return None


def _health(name: str) -> str | None:
    """The container's health while it runs ("starting", "healthy", "unhealthy"), else its state
    ("exited", "dead"); None when Docker does not know it."""
    proc = subprocess.run(
        [
            "docker",
            "inspect",
            "--format",
            "{{.State.Status}} {{if .State.Health}}{{.State.Health.Status}}{{end}}",
            name,
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        return None
    status, _, health = proc.stdout.strip().partition(" ")
    return health if status == "running" and health else status or None


def _last_output(name: str) -> str:
    """The container's last lines, for the infra reason (the proxy never prints its key)."""
    proc = subprocess.run(
        ["docker", "logs", "--tail", "5", name], capture_output=True, text=True, check=False
    )
    text = " | ".join(line for line in (proc.stdout + proc.stderr).splitlines() if line.strip())
    return text[-300:] or "no output"


def build_command(root: Path = ROOT) -> int:
    """`uv run foundry build`: builds the runner image for the code on disk and prints its tag."""
    tag = image_tag(root)
    try:
        image = ensure_image(tag, root, say=lambda line: print(line, file=sys.stderr))
    except RunnerError as err:
        print(f"foundry build: {err}", file=sys.stderr)
        return 1
    print(image.tag)
    print(f"id: {image.id}", file=sys.stderr)
    return 0
