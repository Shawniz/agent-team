"""guard: refuse recursive deletes outside the session's folder (a Claude Code hook).

    agt guard        reads a PreToolUse hook payload on stdin; exit 2 refuses the command

Launched sessions run in auto mode; this hook is the fixed rule under it (owner's decision).
It refuses a Bash command that deletes recursively (`rm -r`, `find -delete` or `-exec rm`,
`git clean`) unless every target is inside the session's root: AGT_GUARD_ROOT (set by
`agt launch`) or the git top level of the session's folder. Deleting the root itself, a
target it can't resolve (`$VAR`, `$(...)`, backticks, `xargs`), and a delete after a `cd`
in the same command are refused too. Other tools and commands pass; the refusal's reason
goes to Claude on stderr. Wired in with `--settings "$(settings_json())"`.
"""

from __future__ import annotations

import json
import os
import shlex
import subprocess
import sys

OPERATORS = {";", "&&", "||", "|", "&", "|&", "(", ")", ";;"}
PREFIXES = {"sudo", "env", "command", "exec", "nohup", "time", "nice"}
SHELLS = {"sh", "bash", "zsh", "dash"}
CDS = {"cd", "pushd", "popd"}
UNRESOLVED = ("$", "`")
GLOB = "*?["


def settings_json() -> str:
    hook = {"type": "command", "command": "agt guard"}
    return json.dumps({"hooks": {"PreToolUse": [{"matcher": "Bash", "hooks": [hook]}]}})


def _segments(command: str) -> list[list[str]]:
    lexer = shlex.shlex(command.replace("\n", " ; "), posix=True, punctuation_chars=True)
    lexer.whitespace_split = True
    segments: list[list[str]] = [[]]
    for token in lexer:
        if token in OPERATORS or set(token) <= set("();&|"):
            segments.append([])
        else:
            segments[-1].append(token)
    return [s for s in segments if s]


def _strip_prefixes(words: list[str]) -> list[str]:
    while words and (words[0] in PREFIXES or ("=" in words[0] and not words[0].startswith("-"))):
        words = words[1:]
    return words


def problem(command: str, *, cwd: str, root: str) -> str | None:
    """Why `command` must not run, or None."""
    try:
        segments = _segments(command)
    except ValueError as e:
        return f"can't parse the command ({e})"
    saw_cd = False
    for words in segments:
        words = _strip_prefixes(words)
        if not words:
            continue
        name = os.path.basename(words[0])
        if name in CDS:
            saw_cd = True
        elif name in SHELLS and "-c" in words[1:-1]:
            inner = words[words.index("-c") + 1]
            if reason := problem(inner, cwd=cwd, root=root):
                return reason
        elif reason := _deletes(name, words[1:], cwd=cwd, root=root, saw_cd=saw_cd):
            return reason
    return None


def _deletes(name: str, args: list[str], *, cwd: str, root: str, saw_cd: bool) -> str | None:
    targets: list[str] = []
    whole_root_ok = False
    if name == "xargs":
        rest = _after_options(args)
        if rest and _is_recursive_delete(os.path.basename(rest[0]), rest[1:]):
            return "can't tell which paths xargs passes to a recursive delete"
        return None
    if not _is_recursive_delete(name, args):
        return None
    if name == "rm":
        targets = _rm_targets(args)
    elif name == "find":
        targets = _until_option(args) or ["."]
        whole_root_ok = True  # find deletes what it matches; its start folder stays
    elif name == "git":
        targets = [args[args.index("-C") + 1]] if "-C" in args[:-1] else ["."]
        whole_root_ok = True  # git clean removes untracked files, not the folder
    if not targets:
        return f"can't tell what `{name}` deletes: no path given"
    if saw_cd:
        return "a recursive delete after a cd in the same command: run it on its own"
    for target in targets:
        if reason := _outside(target, cwd=cwd, root=root, whole_root_ok=whole_root_ok):
            return reason
    return None


def _is_recursive_delete(name: str, args: list[str]) -> bool:
    if name == "rm":
        flags = [a for a in _until_double_dash(args) if a.startswith("-")]
        short = "".join(f[1:] for f in flags if not f.startswith("--"))
        return "--recursive" in flags or "r" in short or "R" in short
    if name == "find":
        execs = [args[i + 1] for i, a in enumerate(args[:-1]) if a in ("-exec", "-execdir", "-ok")]
        return "-delete" in args or any(os.path.basename(e) == "rm" for e in execs)
    if name == "git":
        return "clean" in args
    return False


def _until_double_dash(args: list[str]) -> list[str]:
    return args[: args.index("--")] if "--" in args else args


def _rm_targets(args: list[str]) -> list[str]:
    if "--" in args:
        i = args.index("--")
        return [a for a in args[:i] if not a.startswith("-")] + args[i + 1 :]
    return [a for a in args if not a.startswith("-")]


def _after_options(args: list[str]) -> list[str]:
    i = 0
    while i < len(args) and args[i].startswith("-"):
        i += 1
    return args[i:]


def _until_option(args: list[str]) -> list[str]:
    paths = []
    for a in args:
        if a.startswith(("-", "(", "!")):
            break
        paths.append(a)
    return paths


def _outside(target: str, *, cwd: str, root: str, whole_root_ok: bool) -> str | None:
    if any(c in target for c in UNRESOLVED):
        return f"can't tell which path {target!r} is"
    path = os.path.expanduser(target)
    glob_at = min((path.index(c) for c in GLOB if c in path), default=None)
    if glob_at is not None:
        path = os.path.dirname(path[:glob_at]) or "."
        whole_root_ok = True  # the root's contents, not the root
    resolved = os.path.realpath(os.path.join(cwd, path))
    real_root = os.path.realpath(root)
    if resolved == real_root:
        return None if whole_root_ok else f"{target} is the session's whole folder ({root})"
    if resolved.startswith(real_root + os.sep):
        return None
    return f"{target} is outside the session's folder ({root})"


def _root(cwd: str) -> str:
    if root := os.environ.get("AGT_GUARD_ROOT"):
        return root
    r = subprocess.run(
        ["git", "-C", cwd, "rev-parse", "--show-toplevel"],
        capture_output=True,
        text=True,
        check=False,
    )
    return r.stdout.strip() if r.returncode == 0 else cwd


def main(argv: list[str], prog: str = "agt guard") -> int:
    if argv:
        print(f"usage: {prog}  (reads a Claude Code PreToolUse payload on stdin)", file=sys.stderr)
        return 2
    try:
        payload = json.load(sys.stdin)
    except json.JSONDecodeError as e:
        print(f"agt guard: refused: unreadable hook payload ({e})", file=sys.stderr)
        return 2
    if payload.get("tool_name") != "Bash":
        return 0
    cwd = payload.get("cwd") or os.getcwd()
    command = payload.get("tool_input", {}).get("command", "")
    if reason := problem(command, cwd=cwd, root=_root(cwd)):
        print(f"agt guard: refused: {reason}", file=sys.stderr)
        return 2
    return 0
