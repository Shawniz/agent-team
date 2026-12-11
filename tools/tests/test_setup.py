"""agt setup: configure a project repo idempotently (labels, files; the ruleset later)."""

import base64
from pathlib import Path

import pytest
from fakeapi import Reply

from agt import github, setup

REPO = "/repos/o/r"
LABELS = f"GET {REPO}/labels?per_page=100"


def label(name: str, color: str, description: str) -> dict:
    return {"name": name, "color": color, "description": description}


WANTED = [label(*spec) for spec in setup.LABELS]


@pytest.fixture
def gh(api):
    api.on(f"GET {REPO}", Reply(body={"full_name": "o/r", "default_branch": "main"}))
    return github.GitHub("t", api_url=api.url, sleep=lambda s: None)


def writes(api) -> list[tuple[str, object]]:
    return [(r["route"], r["body"]) for r in api.requests if not r["route"].startswith("GET")]


def test_creates_missing_labels(api, gh, capsys):
    api.on(LABELS, Reply(body=[label("bug", "d73a4a", "Something isn't working")]))
    for w in WANTED:
        api.on(f"POST {REPO}/labels", Reply(201, w))
    setup.ensure_labels(gh, "o/r")
    assert writes(api) == [(f"POST {REPO}/labels", w) for w in WANTED]
    out = capsys.readouterr().out
    for w in WANTED:
        assert f"label {w['name']}: created\n" in out


def test_second_run_changes_nothing(api, gh, capsys):
    api.on(LABELS, Reply(body=WANTED))
    setup.ensure_labels(gh, "o/r")
    assert writes(api) == []
    assert capsys.readouterr().out.count(": unchanged\n") == len(WANTED)


def test_wrong_color_description_or_case_is_corrected(api, gh, capsys):
    stale = [dict(w) for w in WANTED]
    stale[0]["color"] = "ffffff"
    stale[1]["description"] = "old"
    stale[2]["name"] = stale[2]["name"].upper()
    api.on(LABELS, Reply(body=stale))
    for i in range(3):
        api.on(f"PATCH {REPO}/labels/{stale[i]['name']}", Reply(200, WANTED[i]))
    setup.ensure_labels(gh, "o/r")
    assert writes(api) == [
        (
            f"PATCH {REPO}/labels/{stale[i]['name']}",
            {"new_name": w["name"], "color": w["color"], "description": w["description"]},
        )
        for i, w in enumerate(WANTED[:3])
    ]
    assert capsys.readouterr().out.count(": updated\n") == 3


def test_labels_with_colons_are_url_quoted(api, gh):
    assert setup.label_path("o/r", "in-progress:eng-1") == f"{REPO}/labels/in-progress%3Aeng-1"


def test_missing_repo_is_reported(api):
    gh = github.GitHub("t", api_url=api.url, sleep=lambda s: None)
    with pytest.raises(github.GitHubError, match=f"GitHub GET {REPO}: 404 Not Found"):
        setup.run(gh, "o/r")


def test_repo_must_be_owner_slash_name(run_tool, repo):
    r = run_tool("agt", "setup", "just-a-name")
    assert r.returncode == 2
    assert "owner/name" in r.stderr


# ------------------------------------------------------------------ files

CONTENTS = f"{REPO}/contents"


def b64(text: str) -> str:
    return base64.b64encode(text.encode()).decode()


def on_file(api, path: str, text: str | None, reads: int = 1) -> None:
    """GitHub's contents reply for `path` on main (`reads` times): the file, or 404 if None."""
    reply = (
        Reply(404, {"message": "Not Found"})
        if text is None
        else Reply(body={"sha": f"sha-{path}", "content": b64(text)[:20] + "\n" + b64(text)[20:]})
    )
    api.on(f"GET {CONTENTS}/{path}?ref=main", *[reply] * reads)


def test_missing_file_is_created_on_the_default_branch(api, gh, capsys):
    on_file(api, ".github/ISSUE_TEMPLATE/bug.yml", None)
    api.on(f"PUT {CONTENTS}/.github/ISSUE_TEMPLATE/bug.yml", Reply(201, {}))
    setup.ensure_file(gh, "o/r", "main", ".github/ISSUE_TEMPLATE/bug.yml", "x: 1\n", True)
    assert writes(api) == [
        (
            f"PUT {CONTENTS}/.github/ISSUE_TEMPLATE/bug.yml",
            {
                "message": "agt setup: add .github/ISSUE_TEMPLATE/bug.yml",
                "content": b64("x: 1\n"),
                "branch": "main",
            },
        )
    ]
    assert capsys.readouterr().out == "file .github/ISSUE_TEMPLATE/bug.yml: created\n"


def test_same_file_is_unchanged(api, gh, capsys):
    on_file(api, "a.yml", "x: 1\n")
    setup.ensure_file(gh, "o/r", "main", "a.yml", "x: 1\n", True)
    assert writes(api) == []
    assert capsys.readouterr().out == "file a.yml: unchanged\n"


def test_different_template_is_updated_with_its_sha(api, gh, capsys):
    on_file(api, "a.yml", "old\n")
    api.on(f"PUT {CONTENTS}/a.yml", Reply(200, {}))
    setup.ensure_file(gh, "o/r", "main", "a.yml", "new\n", True)
    assert writes(api)[0][1] == {
        "message": "agt setup: update a.yml",
        "content": b64("new\n"),
        "branch": "main",
        "sha": "sha-a.yml",
    }
    assert capsys.readouterr().out == "file a.yml: updated\n"


def test_existing_agentconfig_is_never_overwritten(api, gh, capsys):
    on_file(api, ".agentconfig", "[pr]\n\tmaxLines = 300\n")
    setup.ensure_file(gh, "o/r", "main", ".agentconfig", "other\n", False)
    assert writes(api) == []
    assert capsys.readouterr().out == "file .agentconfig: exists, left as is\n"


def test_other_errors_are_not_treated_as_missing(api, gh):
    api.on(f"GET {CONTENTS}/a.yml?ref=main", Reply(403, {"message": "Forbidden"}))
    with pytest.raises(github.GitHubError, match="403 Forbidden"):
        setup.ensure_file(gh, "o/r", "main", "a.yml", "x\n", True)


def test_agentconfig_pins_the_installed_major_minor(monkeypatch):
    monkeypatch.setattr(setup.version_check, "installed", lambda: "2.3.4")
    text = setup.file_content("agentconfig")
    assert "\tversion = 2.3  " in text
    assert text.count("version = ") == 1


@pytest.mark.parametrize("name", ["issue-lint.yml", "pr-checks.yml"])
def test_workflow_stub_calls_this_repos_workflow_at_the_pin(name):
    text = setup.file_content(f"workflows/{name}", "2.3")
    assert f"    uses: Shawniz/agent-team/.github/workflows/{name}@v2.3\n" in text
    here = Path(__file__).resolve().parents[2]
    assert (here / ".github" / "workflows" / name).is_file()


def test_project_pin_is_read_from_agentconfig():
    entry = {"content": b64("[agt]\n\tversion = 2.3.1  # pinned\n")}
    assert setup.project_pin(entry) == "2.3.1"


def test_project_without_agentconfig_gets_the_installed_pin(monkeypatch):
    monkeypatch.setattr(setup.version_check, "installed", lambda: "2.3.4")
    assert setup.project_pin(None) == "2.3"


@pytest.mark.parametrize("text", ["[pr]\n\tmaxLines = 300\n", "[agt]\n\tversion = latest\n"])
def test_agentconfig_without_a_valid_pin_stops_setup_but_not_doctor(api, gh, text, capsys):
    api.on(f"GET {REPO}", Reply(body={"default_branch": "main"}))
    for _ in range(2):
        api.on(LABELS, Reply(body=WANTED))
    on_file(api, ".agentconfig", text, reads=2)
    assert setup.project_pin({"content": b64(text)}) is None
    with pytest.raises(setup.AgtError, match="no valid agt.version"):
        setup.run(gh, "o/r")
    api.on(f"GET {REPO}/rulesets?per_page=100", Reply(403, {"message": "Upgrade to GitHub Pro"}))
    for path, _, _ in setup.FILES[:3]:
        on_file(api, path, None)
    assert setup.run(gh, "o/r", apply=False) is False
    assert (
        "workflow stubs: unknown (no valid agt.version to pin them to)\n" in capsys.readouterr().out
    )


def test_project_checks_come_from_agentconfig():
    text = "[review]\n\trequiredCheck = ci / test\n\trequiredCheck = lint\n"
    assert setup.agentconfig_values({"content": b64(text)}, "review.requiredCheck") == [
        "ci / test",
        "lint",
    ]
    assert setup.agentconfig_values({"content": b64("[pr]\n")}, "review.requiredCheck") == []


def test_this_repos_issue_templates_match_the_packaged_ones():
    here = Path(__file__).resolve().parents[2] / ".github" / "ISSUE_TEMPLATE"
    names = sorted(p.name for p in here.iterdir())
    assert names == ["bug.yml", "config.yml", "feature.yml"]
    for name in names:
        assert (here / name).read_text() == setup.file_content(f"ISSUE_TEMPLATE/{name}")


def test_run_with_everything_in_place_writes_nothing(api, gh, capsys):
    api.on(LABELS, Reply(body=WANTED))
    for path, template, _ in setup.FILES:
        on_file(api, path, setup.file_content(template), 2 if path == ".agentconfig" else 1)
    rulesets = [
        {**r, "id": i, "source_type": "Repository"} for i, r in enumerate(setup.rulesets.RULESETS)
    ]
    api.on(f"GET {REPO}/rulesets?per_page=100", Reply(body=rulesets))
    for r in rulesets:
        api.on(f"GET {REPO}/rulesets/{r['id']}", Reply(body=r))
    setup.run(gh, "o/r")
    assert writes(api) == []
    out = capsys.readouterr().out.splitlines()
    assert out[0] == "Setting up o/r (default branch main)"
    assert out[-len(setup.FILES) - 2 : -2] == [f"file {p}: unchanged" for p, _, _ in setup.FILES]
    assert out[-2:] == [f"ruleset {r['name']}: unchanged" for r in setup.rulesets.RULESETS]


# ------------------------------------------------------------ check mode (agt doctor)


def test_check_mode_reports_labels_without_writing(api, gh, capsys):
    stale = [dict(w) for w in WANTED[1:]]
    stale[0]["color"] = "ffffff"
    api.on(LABELS, Reply(body=stale))
    assert setup.ensure_labels(gh, "o/r", apply=False) is False
    assert writes(api) == []
    out = capsys.readouterr().out
    assert "label needs-triage: missing\n" in out
    assert "label needs-info: differs\n" in out
    assert "label ready: ok\n" in out


def test_check_mode_reports_files_without_writing(api, gh, capsys):
    on_file(api, "a.yml", None)
    on_file(api, "b.yml", "old\n")
    on_file(api, "c.yml", "same\n")
    on_file(api, ".agentconfig", "theirs\n")
    results = [
        setup.ensure_file(gh, "o/r", "main", "a.yml", "new\n", True, apply=False),
        setup.ensure_file(gh, "o/r", "main", "b.yml", "new\n", True, apply=False),
        setup.ensure_file(gh, "o/r", "main", "c.yml", "same\n", True, apply=False),
        setup.ensure_file(gh, "o/r", "main", ".agentconfig", "ours\n", False, apply=False),
    ]
    assert results == [False, False, True, True]
    assert writes(api) == []
    assert capsys.readouterr().out == (
        "file a.yml: missing\nfile b.yml: differs\nfile c.yml: ok\nfile .agentconfig: ok\n"
    )


def test_a_file_the_branch_rules_block_is_reported_not_fatal(api, gh, capsys):
    on_file(api, "a.yml", "old\n")
    api.on(
        f"PUT {CONTENTS}/a.yml",
        Reply(
            409,
            {"message": "Repository rule violations found\n\nCannot update this protected ref."},
        ),
    )
    assert not setup.ensure_file(gh, "o/r", "main", "a.yml", "new\n", True)
    assert capsys.readouterr().out == (
        "file a.yml: blocked by the branch rules; update it in a PR (agt setup --files)\n"
    )


def test_other_write_conflicts_still_fail(api, gh):
    on_file(api, "a.yml", "old\n")
    api.on(f"PUT {CONTENTS}/a.yml", Reply(409, {"message": "a.yml does not match sha"}))
    with pytest.raises(github.GitHubError, match="does not match"):
        setup.ensure_file(gh, "o/r", "main", "a.yml", "new\n", True)


def test_files_are_written_into_the_checkout(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(setup.version_check, "installed", lambda: "0.3.1")
    (tmp_path / ".agentconfig").write_text("[agt]\n\tversion = 0.2\n")
    bug = tmp_path / ".github/ISSUE_TEMPLATE/bug.yml"
    bug.parent.mkdir(parents=True)
    bug.write_text("old form\n")
    assert setup.write_files(tmp_path)
    assert bug.read_text() == setup.file_content("ISSUE_TEMPLATE/bug.yml")
    assert (tmp_path / ".agentconfig").read_text() == "[agt]\n\tversion = 0.2\n"
    stub = (tmp_path / ".github/workflows/agt-pr-checks.yml").read_text()
    assert "@v0.2" in stub  # the project's pin, not the installed agt's
    out = capsys.readouterr().out
    assert "file .github/ISSUE_TEMPLATE/bug.yml: updated\n" in out
    assert "file .github/ISSUE_TEMPLATE/feature.yml: created\n" in out
    assert "file .agentconfig: exists, left as is\n" in out
    assert setup.write_files(tmp_path)
    assert "updated" not in capsys.readouterr().out
