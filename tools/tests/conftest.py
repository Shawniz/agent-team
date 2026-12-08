"""Shared fixtures: hermetic git repos built in tmp_path. Nothing here touches GitHub."""

from __future__ import annotations

import os
import shutil
import subprocess
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import fakeapi
import fakeapps
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa

TOOLS = Path(__file__).resolve().parents[1]


def git(*args: str, cwd: Path) -> str:
    r = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, check=True)
    return r.stdout.strip()


@pytest.fixture(autouse=True)
def hermetic_git(tmp_path_factory, monkeypatch):
    """Isolate every test from the user's global and system git config."""
    home = tmp_path_factory.mktemp("home")
    gitconfig = home / ".gitconfig"
    gitconfig.write_text(
        "[user]\n\tname = Test\n\temail = test@example.invalid\n"
        "[init]\n\tdefaultBranch = main\n"
        "[advice]\n\tdetachedHead = false\n"
    )
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(gitconfig))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")


@dataclass
class Repo:
    """A main checkout `proj` cloned from a bare `origin.git`, both under `root`."""

    root: Path
    origin: Path
    main: Path

    def git(self, *args: str, cwd: Path | None = None) -> str:
        return git(*args, cwd=cwd or self.main)

    def commit(self, name: str, content: str, cwd: Path | None = None) -> None:
        where = cwd or self.main
        (where / name).write_text(content)
        self.git("add", name, cwd=where)
        self.git("commit", "-q", "-m", f"add {name}", cwd=where)

    def add_worktree(self, branch: str) -> Path:
        path = self.root / f"proj-{branch.replace('/', '-')}"
        self.git("worktree", "add", "-q", str(path), "-b", branch)
        return path


@pytest.fixture
def repo(tmp_path, monkeypatch) -> Repo:
    root = tmp_path.resolve()
    origin = root / "origin.git"
    git("init", "-q", "--bare", str(origin), cwd=root)
    main = root / "proj"
    git("clone", "-q", str(origin), str(main), cwd=root)
    r = Repo(root=root, origin=origin, main=main)
    r.commit("README.md", "hello\n")
    r.git("push", "-q", "-u", "origin", "main")
    r.git("remote", "set-head", "origin", "main")
    monkeypatch.chdir(main)
    return r


Run = Callable[..., subprocess.CompletedProcess[str]]


@pytest.fixture
def run_tool() -> Run:
    """Run a command by its alias name (e.g. "issue-lint") in the current directory."""

    def run(name: str, *args: str) -> subprocess.CompletedProcess[str]:
        exe = shutil.which(name)
        assert exe, f"{name} is not on PATH"
        return subprocess.run([exe, *args], capture_output=True, text=True, check=False)

    return run


@pytest.fixture
def fake_gh(tmp_path, monkeypatch) -> Callable[[str], None]:
    """Put a `gh` on PATH whose body is the given shell script (it sees gh's arguments)."""
    bin_dir = tmp_path / "fake-bin"
    bin_dir.mkdir()
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ['PATH']}")

    def install(script: str) -> None:
        gh = bin_dir / "gh"
        gh.write_text("#!/bin/sh\n" + script)
        gh.chmod(0o755)

    return install


@pytest.fixture
def hooks_dir() -> Path:
    """The pre-commit hook folder."""
    return TOOLS / "hooks"


@pytest.fixture
def api():
    """A running fake GitHub API (see fakeapi.py)."""
    with fakeapi.serve() as fake:
        yield fake


@pytest.fixture(scope="session")
def key() -> rsa.RSAPrivateKey:
    """A generated App key (slow to make, so shared)."""
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


@pytest.fixture
def config_file(tmp_path) -> Path:
    """An apps.toml with all three roles (fakeapps.CONFIG)."""
    path = tmp_path / ".config" / "agt" / "apps.toml"
    path.parent.mkdir(parents=True)
    path.write_text(fakeapps.CONFIG)
    return path


@pytest.fixture
def keychain(tmp_path, monkeypatch):
    """A fake `security`: `install(item, value)` stores a value; missing items exit 44."""
    bin_dir = tmp_path / "fake-security"
    bin_dir.mkdir()
    store = tmp_path / "keychain"
    store.mkdir()
    script = bin_dir / "security"
    script.write_text(
        "#!/bin/sh\n"
        f'echo "$@" >> "{store}/calls"\n'
        '[ "$1" = find-generic-password ] && [ "$2" = -s ] || exit 2\n'
        f'f="{store}/$3"\n'
        '[ -f "$f" ] || { echo "The specified item could not be found." >&2; exit 44; }\n'
        '[ "$4" = -w ] && cat "$f"\n'
        "exit 0\n"
    )
    script.chmod(0o755)
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ['PATH']}")

    def install(item: str, value: str) -> None:
        (store / item).write_text(value + "\n")

    install.calls = lambda: (store / "calls").read_text().splitlines()
    return install
