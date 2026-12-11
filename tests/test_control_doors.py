"""The env's doors as control uses them (src/foundry/control.py), against a fake HTTP transport."""

from __future__ import annotations

import json
from pathlib import Path

import httpx
import pytest

from foundry.control import ControlError, EnvDoors, WorldClock

TOKEN = "s3cret-control-token"


def doors(handler) -> tuple[EnvDoors, list[httpx.Request]]:
    seen: list[httpx.Request] = []

    def record(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return handler(request)

    return (
        EnvDoors(
            env="todo",
            control_url="http://control",
            api_url="http://api",
            mcp_url="http://mcp/mcp",
            token=TOKEN,
            transport=httpx.MockTransport(record),
        ),
        seen,
    )


def test_from_env_reads_the_ports_and_the_token(tmp_path: Path) -> None:
    (tmp_path / "envs" / "todo").mkdir(parents=True)
    (tmp_path / "envs" / "todo" / ".env").write_text(
        "TODO_API_PORT=8180\nTODO_MCP_PORT=8100\nTODO_CONTROL_PORT=9100\nSIMS_CONTROL_TOKEN=tok\n"
    )
    d = EnvDoors.from_env("todo", root=tmp_path)
    assert (d.control_url, d.api_url, d.mcp_url) == (
        "http://localhost:9100",
        "http://localhost:8180",
        "http://localhost:8100/mcp",
    )
    assert d.token == "tok" and "tok" not in repr(d)


def test_from_env_names_what_is_missing(tmp_path: Path) -> None:
    with pytest.raises(ControlError, match=r"envs/todo/.env: not found"):
        EnvDoors.from_env("todo", root=tmp_path)
    (tmp_path / "envs" / "todo").mkdir(parents=True)
    (tmp_path / "envs" / "todo" / ".env").write_text("TODO_API_PORT=8180\n")
    with pytest.raises(ControlError, match="TODO_CONTROL_PORT is not set"):
        EnvDoors.from_env("todo", root=tmp_path)


def test_for_stack_uses_the_ports_docker_picked_and_the_envs_token(tmp_path: Path) -> None:
    (tmp_path / "envs" / "todo").mkdir(parents=True)
    (tmp_path / "envs" / "todo" / ".env").write_text(
        "TODO_CONTROL_PORT=9100\nSIMS_CONTROL_TOKEN=tok\n"
    )
    ports = {"control": 55002, "backend": 55001, "mcp": 55003, "frontend": 55004}
    d = EnvDoors.for_stack("todo", "todo-s2", ports, root=tmp_path)
    assert (d.control_url, d.api_url, d.mcp_url) == (
        "http://127.0.0.1:55002",
        "http://127.0.0.1:55001",
        "http://127.0.0.1:55003/mcp",
    )
    assert d.token == "tok"
    with pytest.raises(ControlError, match="todo-s2 publishes no port for control"):
        EnvDoors.for_stack("todo", "todo-s2", {"backend": 1, "mcp": 2}, root=tmp_path)


def test_health_ok_down_and_unreachable() -> None:
    ok, _ = doors(lambda r: httpx.Response(200, json={"db": "ok", "backend": "ok", "mcp": "ok"}))
    assert ok.health().ok

    down, _ = doors(
        lambda r: httpx.Response(
            503, json={"detail": {"db": "ok", "backend": "down: ConnectError"}}
        )
    )
    health = down.health()
    assert not health.ok
    assert health.services == {"db": "ok", "backend": "down: ConnectError"}
    assert health.error == "HTTP 503"

    def refuse(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("Connection refused", request=request)

    gone, _ = doors(refuse)
    health = gone.health()
    assert not health.ok and health.services is None and "Connection refused" in health.error


def test_the_token_goes_on_reset_and_verify_only() -> None:
    def answer(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/verify":
            return httpx.Response(200, json={"task": "todo/001", "passed": True, "reasons": []})
        if request.url.path == "/meta/today":
            return httpx.Response(200, json=W007_CLOCK)
        if request.url.path == "/reset":
            return httpx.Response(200, json={"status": "reset", **json.loads(request.content)})
        return httpx.Response(200, json={"status": "ok"})

    d, seen = doors(answer)
    d.health()
    assert d.reset("w007")["world"] == "w007"
    assert d.verify("todo/001")["passed"] is True
    assert d.world_clock() == WorldClock(today="2027-01-04", time="07:15:00", world="w007")
    sent = {r.url.path: r.headers.get("authorization") for r in seen}
    assert sent == {
        "/health": None,
        "/reset": f"Bearer {TOKEN}",
        "/verify": f"Bearer {TOKEN}",
        "/meta/today": None,
    }


W007_CLOCK = {"today": "2027-01-04", "now": "2027-01-04T07:15:00", "world": "w007"}


def test_the_backend_door_sends_a_call_as_the_page_does_and_returns_any_answer() -> None:
    """The hand gates' steps (src/foundry/gates.py): no token, the answer kept whatever its status."""

    def answer(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/tasks/99":
            return httpx.Response(404, json={"detail": "no task 99"})
        return httpx.Response(200, json={"id": 5, "done": True})

    d, seen = doors(answer)
    assert d.backend("POST", "/tasks/5/complete").json() == {"id": 5, "done": True}
    assert d.backend("PATCH", "/tasks/99", {"due_date": "2026-12-31"}).status_code == 404
    assert [(r.method, r.url.path, r.headers.get("authorization")) for r in seen] == [
        ("POST", "/tasks/5/complete", None),
        ("PATCH", "/tasks/99", None),
    ]
    assert json.loads(seen[1].content) == {"due_date": "2026-12-31"}

    def refuse(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("Connection refused", request=request)

    gone, _ = doors(refuse)
    with pytest.raises(ControlError, match="POST /tasks/5/complete: ConnectError"):
        gone.backend("POST", "/tasks/5/complete")


def test_world_names_are_the_envs_world_files_sorted(tmp_path: Path) -> None:
    from foundry.control import world_names

    worlds = tmp_path / "envs" / "todo" / "worlds"
    (worlds / "words").mkdir(parents=True)
    for name in ("w010.sql", "w000.sql", "w002.sql", "generate.py", "w1.sql", "notes.sql"):
        (worlds / name).write_text("")
    assert world_names("todo", tmp_path) == ["w000", "w002", "w010"]
    assert world_names("missing", tmp_path) == []


def test_reset_names_its_world_and_w000_by_default() -> None:
    def answer(request: httpx.Request) -> httpx.Response:
        world = json.loads(request.content)["world"]
        return httpx.Response(200, json={"status": "reset", "world": world, "now": "x"})

    d, seen = doors(answer)
    d.reset()
    d.reset("w012")
    assert [json.loads(r.content) for r in seen] == [{"world": "w000"}, {"world": "w012"}]


def test_a_reset_that_loads_another_world_is_an_error() -> None:
    d, _ = doors(lambda r: httpx.Response(200, json={"status": "reset", "world": "w000"}))
    with pytest.raises(ControlError, match="asked for world w003"):
        d.reset("w003")


def test_the_world_clock_gives_the_time_of_day_and_now() -> None:
    d, _ = doors(lambda r: httpx.Response(200, json=W007_CLOCK))
    clock = d.world_clock()
    assert clock.now == "2027-01-04T07:15:00" and clock.time == "07:15:00"


def test_a_refused_reset_or_a_bad_verdict_is_an_error() -> None:
    d, _ = doors(lambda r: httpx.Response(401, text="missing or wrong control token"))
    with pytest.raises(ControlError, match="/reset: HTTP 401"):
        d.reset()
    d, _ = doors(lambda r: httpx.Response(200, json={"nope": 1}))
    with pytest.raises(ControlError, match="not a verdict"):
        d.verify("todo/001")


@pytest.mark.parametrize(
    "body",
    [
        {**W007_CLOCK, "today": "03/12/2026"},
        {**W007_CLOCK, "today": "2027-13-40"},
        {"today": "2026-12-03"},  # before 3.4b: a date only
        {**W007_CLOCK, "now": "2027-01-04 07:15"},
        {**W007_CLOCK, "now": "2027-01-04T25:15:00"},
        {**W007_CLOCK, "now": "2027-01-05T07:15:00"},  # another day than `today`
        {**W007_CLOCK, "world": "seed"},
        {**W007_CLOCK, "world": None},
        {},
        [],
    ],
)
def test_the_world_clock_refuses_anything_but_a_date_a_time_and_a_world(body) -> None:
    d, _ = doors(lambda r: httpx.Response(200, json=body))
    with pytest.raises(ControlError, match="expected"):
        d.world_clock()
