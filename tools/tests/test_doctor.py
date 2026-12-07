"""agt doctor: setup's steps in check mode, plus tools on PATH and the project's version pin."""

import base64
import os
import shutil
from importlib.metadata import version

import pytest
from fakeapi import Reply

from agt import doctor, github, rulesets, setup

REPO = "/repos/o/r"
PIN = ".".join(version("agt").split(".")[:2])


def b64(text: str) -> str:
    return base64.b64encode(text.encode()).decode()


def configured(api, agentconfig: str | None = None) -> None:
    """A project agt setup has fully configured; `agentconfig` replaces its .agentconfig."""
    api.on(f"GET {REPO}", *[Reply(body={"default_branch": "main"})] * 2)  # setup check, pin
    api.on(
        f"GET {REPO}/labels?per_page=100",
        Reply(body=[{"name": n, "color": c, "description": d} for n, c, d in setup.LABELS]),
    )
    for path, template, _ in setup.FILES:
        text = setup.file_content(template)
        if path == ".agentconfig" and agentconfig is not None:
            text = agentconfig
        reads = 3 if path == ".agentconfig" else 1  # also read for the stubs' pin and by doctor
        entry = Reply(body={"sha": "s", "content": b64(text)})
        api.on(f"GET {REPO}/contents/{path}?ref=main", *[entry] * reads)
    ours = [{**r, "id": i, "source_type": "Repository"} for i, r in enumerate(rulesets.RULESETS)]
    api.on(f"GET {REPO}/rulesets?per_page=100", Reply(body=ours))
    for r in ours:
        api.on(f"GET {REPO}/rulesets/{r['id']}", Reply(body=r))


@pytest.fixture
def gh(api):
    return github.GitHub("t", api_url=api.url, sleep=lambda s: None)


@pytest.fixture
def all_tools(tmp_path, monkeypatch):
    bin_dir = tmp_path / "doctor-bin"
    bin_dir.mkdir()
    for tool in [t for t in doctor.TOOLS if shutil.which(t) is None]:  # never shadow real git
        (bin_dir / tool).write_text("#!/bin/sh\n")
        (bin_dir / tool).chmod(0o755)
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ['PATH']}")


def test_configured_project_is_clean(api, gh, all_tools, capsys):
    configured(api)
    assert doctor.run(gh, "o/r") == 0
    out = capsys.readouterr().out
    assert out.startswith("Checking o/r (default branch main)\n")
    assert f"agt.version: ok ({PIN})\n" in out
    assert out.endswith("doctor: clean\n")
    assert not [r for r in api.requests if not r["route"].startswith("GET")]


def test_missing_tool_is_a_problem(api, gh, all_tools, monkeypatch, capsys):
    monkeypatch.setattr(doctor, "TOOLS", (*doctor.TOOLS, "no-such-tool"))
    configured(api)
    assert doctor.run(gh, "o/r") == 1
    out = capsys.readouterr().out
    assert "tool no-such-tool: missing\n" in out
    assert out.endswith("doctor: problems found (agt setup o/r fixes labels, files, rulesets)\n")


@pytest.mark.parametrize(
    ("agentconfig", "line"),
    [
        ("[agt]\n\tversion = 9.9\n", "agt.version: differs (pinned 9.9, installed "),
        ("[pr]\n\tmaxLines = 400\n", "agt.version: missing (.agentconfig pins no agt.version)"),
    ],
)
def test_version_pin_problems(api, gh, all_tools, capsys, agentconfig, line):
    configured(api, agentconfig)
    assert doctor.run(gh, "o/r") == 1
    assert line in capsys.readouterr().out


def test_repo_must_be_owner_slash_name(run_tool, repo):
    r = run_tool("agt", "doctor", "nope")
    assert r.returncode == 2
    assert "owner/name" in r.stderr
