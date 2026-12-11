"""agt doctor: setup's steps in check mode, plus tools, the version pin and the role Apps."""

import base64
import os
import shutil
from importlib.metadata import version

import pytest
from fakeapi import Reply
from fakeapps import pem

from agt import apps, doctor, github, install, rulesets, setup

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


@pytest.fixture(autouse=True)
def skills(monkeypatch):
    """Skills linked from the release (tested in test_install)."""
    monkeypatch.setattr(install, "skills_ok", lambda: True)


@pytest.fixture
def gh(api):
    return github.GitHub("t", api_url=api.url, sleep=lambda s: None)


@pytest.fixture
def good_apps(api, keychain, key, config_file) -> dict:
    """All three Apps set up as docs/setup.md says; returns doctor.run's App arguments."""
    for role, app in apps.load(config_file).items():
        keychain(app.keychain_item, base64.b64encode(pem(key)).decode())
        installation = {"id": app.installation_id, "permissions": apps.PERMISSIONS[role]}
        api.on(f"GET {REPO}/installation", Reply(body=installation))

    def client(token: str) -> github.GitHub:
        return github.GitHub(token, api_url=api.url, sleep=lambda s: None)

    return {"apps_config": config_file, "app_client": client}


@pytest.fixture
def all_tools(tmp_path, monkeypatch):
    bin_dir = tmp_path / "doctor-bin"
    bin_dir.mkdir()
    for tool in [t for t in doctor.TOOLS if shutil.which(t) is None]:  # never shadow real git
        (bin_dir / tool).write_text("#!/bin/sh\n")
        (bin_dir / tool).chmod(0o755)
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ['PATH']}")


def test_configured_project_is_clean(api, gh, good_apps, all_tools, capsys):
    configured(api)
    assert doctor.run(gh, "o/r", **good_apps) == 0
    out = capsys.readouterr().out
    assert out.startswith("Checking o/r (default branch main)\n")
    assert f"agt.version: ok ({PIN})\n" in out
    assert "app engineer: ok (installation 22 on o/r)\n" in out
    assert out.endswith("doctor: clean\n")
    assert not [r for r in api.requests if not r["route"].startswith("GET")]


def test_missing_tool_is_a_problem(api, gh, good_apps, all_tools, monkeypatch, capsys):
    monkeypatch.setattr(doctor, "TOOLS", (*doctor.TOOLS, "no-such-tool"))
    configured(api)
    assert doctor.run(gh, "o/r", **good_apps) == 1
    out = capsys.readouterr().out
    assert "tool no-such-tool: missing\n" in out
    assert out.endswith(
        "doctor: problems found (agt setup o/r fixes labels, files, rulesets; "
        "Apps: docs/setup.md)\n"
    )


@pytest.mark.parametrize(
    ("agentconfig", "line"),
    [
        ("[agt]\n\tversion = 9.9\n", "agt.version: differs (pinned 9.9, installed "),
        ("[pr]\n\tmaxLines = 400\n", "agt.version: missing (.agentconfig pins no agt.version)"),
    ],
)
def test_version_pin_problems(api, gh, good_apps, all_tools, capsys, agentconfig, line):
    configured(api, agentconfig)
    assert doctor.run(gh, "o/r", **good_apps) == 1
    assert line in capsys.readouterr().out


def test_repo_must_be_owner_slash_name(run_tool, repo):
    r = run_tool("agt", "doctor", "nope")
    assert r.returncode == 2
    assert "owner/name" in r.stderr


def app_problem(api, gh, apps_args, capsys) -> str:
    """Run doctor on a configured project; return the engineer App's line."""
    configured(api)
    assert doctor.run(gh, "o/r", **apps_args) == 1
    return next(line for line in capsys.readouterr().out.splitlines() if "app engineer" in line)


def test_missing_keychain_item(api, gh, good_apps, all_tools, keychain, tmp_path, capsys):
    (tmp_path / "keychain" / "agt-engineer").unlink()
    api.replies[f"GET {REPO}/installation"].pop(1)  # the engineer's
    line = app_problem(api, gh, good_apps, capsys)
    assert line == "app engineer: missing (keychain item agt-engineer)"


@pytest.mark.parametrize(
    ("reply", "expected"),
    [
        (
            Reply(404, {"message": "Not Found"}),
            "app engineer: missing (not installed on o/r)",
        ),
        (
            Reply(401, {"message": "A JSON web token could not be decoded"}),
            "app engineer: differs (the key in agt-engineer is not App 12's)",
        ),
        (
            Reply(body={"id": 99, "permissions": apps.PERMISSIONS["engineer"]}),
            "app engineer: differs (installation_id is 22 in apps.toml, 99 on GitHub)",
        ),
        (
            Reply(
                body={"id": 22, "permissions": {**apps.PERMISSIONS["engineer"], "issues": "read"}}
            ),
            "app engineer: differs (permissions: issues read, want write)",
        ),
    ],
)
def test_app_problems(api, gh, good_apps, all_tools, capsys, reply, expected):
    api.replies[f"GET {REPO}/installation"][1] = reply
    assert app_problem(api, gh, good_apps, capsys) == expected


def test_missing_apps_toml(api, gh, good_apps, all_tools, config_file, capsys):
    config_file.unlink()
    configured(api)
    assert doctor.run(gh, "o/r", **good_apps) == 1
    assert "apps: no " in capsys.readouterr().out
