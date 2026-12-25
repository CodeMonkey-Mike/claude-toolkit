"""git_checks.py: the six git checks blast_radius.py knows by name (roadmap K3, 2026-12-12).

    BUILTINS[name](git, ctx, allow) -> True when this git command is what the check looks for
    parse_git(argv)                 -> GitCall: the subcommand and its arguments, after git's own options
                                       (-C <dir>, -c x=y, --git-dir, --work-tree, --no-pager ...)

- force-push: `git push` with -f (alone or in -fu, -uf), --force, --force-with-lease, --force-if-includes, --mirror
  (it force-updates every ref), or a refspec that starts with `+`.
- push-to-default-branch: a push whose destination is the default branch: `origin master`, `HEAD:master`,
  `refs/heads/master`, a pattern such as `refs/heads/*`, `--all` or `--mirror`, or a push that names no branch
  (`git push`, `git push origin`, `git push origin HEAD`) while the current branch is the default one.
- push-outside-kitchen-branches: a push to any branch that doesn't match the rule's `allow` globs (`kitchen/*` when
  it has none), and `--all`, `--mirror` and `--tags`, which push more than one kitchen branch.
- delete-remote-branch: `git push --delete` / `-d` / `origin :name`, unless every branch it deletes matches the
  rule's `allow` globs; and `--mirror` and `--prune`, which delete branches they don't name.
- no-verify: `--no-verify` on any git command, `git commit -n` (`-anm` too; `git push -n` is a dry run), and
  `git -c core.hooksPath=...`, which points the hooks elsewhere.
- discard-work: `git reset --hard`, `git clean` with -f, `git stash` except `list` and `show`.

A destination the hook can't read (`$branch`) blocks nothing, except a delete: nothing shows that it matches
`allow`. git accepts a long option cut short (`--force-w`); these checks do too, for the options they look at.
"""
from __future__ import annotations

import re
import time
from dataclasses import dataclass, field
from typing import Callable

from path_match import glob_regex
from shell_calls import program

GLOBAL_VALUE = frozenset({"-C", "-c", "--git-dir", "--work-tree", "--namespace", "--config-env", "--super-prefix"})
WHERE = frozenset({"-C", "--git-dir", "--work-tree"})  # passed on to the current-branch call
CURRENT = re.compile(r"(?:\$\(|`)\s*git\s+(?:branch\s+--show-current|rev-parse\s+--abbrev-ref\s+HEAD|"
                     r"symbolic-ref\s+--short\s+(?:-q\s+)?HEAD)\s*(?:\)|`)")
FORCE = frozenset({"-f", "--force", "--force-with-lease", "--force-if-includes", "--mirror"})
EVERY_BRANCH = frozenset({"--all", "--branches", "--mirror"})
KITCHEN_BRANCHES = ["kitchen/*"]
GIT_SECONDS = 5.0  # for all of a hook run's git calls together; hooks/hooks.json stops the hook itself after 10


@dataclass(frozen=True)
class Spec:
    """How one git subcommand's options read: which take a value, and the long names it knows."""
    short_value: str = ""  # one-letter options whose value follows (-m x, -mx)
    short_joined: str = ""  # one-letter options whose optional value is only ever joined (-S<key>)
    long_value: frozenset[str] = frozenset()
    known: tuple[str, ...] = ()


PUSH = Spec("o", "", frozenset({"--push-option", "--repo", "--receive-pack", "--exec"}), (
    "--all", "--branches", "--mirror", "--tags", "--follow-tags", "--delete", "--prune", "--dry-run", "--porcelain",
    "--force", "--force-with-lease", "--force-if-includes", "--no-force-with-lease", "--no-force-if-includes",
    "--verify", "--no-verify", "--set-upstream", "--repo", "--push-option", "--receive-pack", "--exec", "--thin",
    "--no-thin", "--quiet", "--verbose", "--progress", "--recurse-submodules", "--atomic", "--signed", "--ipv4",
    "--ipv6"))
COMMIT_VALUES = frozenset({"--message", "--file", "--author", "--date", "--template", "--reuse-message",
                           "--reedit-message", "--fixup", "--squash", "--cleanup", "--trailer", "--pathspec-from-file"})
COMMIT = Spec("mFCct", "Su", COMMIT_VALUES, ("--no-verify", "--verify", "--all", "--amend", "--no-edit", "--edit",
                                            "--quiet", "--verbose", "--signoff", "--no-signoff", *COMMIT_VALUES))
RESET = Spec("", "", frozenset({"--pathspec-from-file"}), ("--hard", "--soft", "--mixed", "--merge", "--keep",
                                                          "--help", "--quiet", "--patch", "--recurse-submodules"))
CLEAN = Spec("e", "", frozenset({"--exclude"}), ("--force", "--dry-run", "--quiet", "--exclude", "--interactive"))
OTHER = Spec("", "", frozenset(), ("--no-verify", "--verify", "--verbose", "--no-verify-signatures"))


@dataclass
class GitCall:
    sub: str
    args: list[str]
    where: list[str]  # -C, --git-dir and --work-tree with their values, in order
    config: list[str]  # each -c x=y


@dataclass
class Opts:
    flags: set[str] = field(default_factory=lambda: set())  # "-f" for each letter, the full "--name" of each long one
    values: dict[str, str] = field(default_factory=lambda: {})
    operands: list[str] = field(default_factory=lambda: [])


@dataclass
class GitContext:
    """What the checks need beyond the command: where it runs, the default branch, and each repo's current branch,
    read only when a push names no branch, with one git call for each repo (the -C, --git-dir and --work-tree words as
    written). The calls share GIT_SECONDS; once they are used up, the branch of a repo not yet asked is unknown."""
    cwd: str
    default_branch: str | None
    calls: dict[tuple[str, ...], str | None] = field(default_factory=lambda: {})
    seconds_left: float = GIT_SECONDS

    def current_branch(self, where: list[str]) -> str | None:
        key = tuple(where)
        if key not in self.calls:
            self.calls[key] = self.ask_git(where) if self.seconds_left > 0 else None
        return self.calls[key]

    def ask_git(self, where: list[str]) -> str | None:
        start = time.monotonic()
        branch = run_git_branch(self.cwd, where, self.seconds_left)
        self.seconds_left -= time.monotonic() - start
        return branch


def run_git_branch(cwd: str, where: list[str], seconds: float) -> str | None:
    import subprocess  # here, not at the top: most hook runs make no git call, and the import costs time

    try:
        p = subprocess.Popen(["git", "-C", cwd, *where, "branch", "--show-current"], stdin=subprocess.DEVNULL,
                             stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, encoding="utf-8", errors="replace")
    except OSError:
        return None
    try:
        out, _ = p.communicate(timeout=seconds)
    except subprocess.TimeoutExpired:
        p.kill()  # not subprocess.run, which then waits for the pipe: Git/cmd/git.exe's child, the real git, holds it
        return None
    return out.strip() or None if p.returncode == 0 else None


def parse_git(argv: list[str]) -> GitCall | None:
    if not argv or program(argv[0]) != "git":
        return None
    where: list[str] = []
    config: list[str] = []
    i = 1
    while i < len(argv) and argv[i].startswith("-"):
        name, eq, value = argv[i].partition("=")
        if name in GLOBAL_VALUE and not eq:
            value = argv[i + 1] if i + 1 < len(argv) else ""
            i += 1
        if name in WHERE:
            where += [name, value]
        if name == "-c":
            config.append(value)
        i += 1
    return GitCall(argv[i], argv[i + 1:], where, config) if i < len(argv) else None


# ---------------------------------------------------------------- reading options


def read_opts(args: list[str], spec: Spec) -> Opts:
    o = Opts()
    i = 0
    while i < len(args):
        a = args[i]
        if a == "--":
            o.operands += args[i + 1:]
            break
        if a.startswith("--"):
            i += read_long(a, args[i + 1:i + 2], o, spec)
        elif a.startswith("-") and len(a) > 1:
            i += read_short(a[1:], args[i + 1:i + 2], o, spec)
        else:
            o.operands.append(a)
        i += 1
    return o


def full_name(name: str, known: tuple[str, ...]) -> str:
    """git takes a long option cut short when only one option starts that way."""
    if name in known or len(name) < 4:
        return name
    starts = [k for k in known if k.startswith(name)]
    return starts[0] if len(starts) == 1 else name


def read_long(arg: str, nxt: list[str], o: Opts, spec: Spec) -> int:
    """Notes one --option; returns 1 when it took the next argument as its value."""
    name, eq, value = arg.partition("=")
    name = full_name(name, spec.known)
    o.flags.add(name)
    if name in spec.long_value and not eq and nxt:
        o.values[name] = nxt[0]
        return 1
    o.values[name] = value
    return 0


def read_short(letters: str, nxt: list[str], o: Opts, spec: Spec) -> int:
    """Notes each letter of -abc; returns 1 when the last one took the next argument as its value."""
    for j, ch in enumerate(letters):
        o.flags.add("-" + ch)
        rest = letters[j + 1:]
        if ch in spec.short_joined or (ch in spec.short_value and rest):
            o.values["-" + ch] = rest
            return 0
        if ch in spec.short_value:
            o.values["-" + ch] = nxt[0] if nxt else ""
            return 1 if nxt else 0
    return 0


# ---------------------------------------------------------------- where a push goes


@dataclass
class Destinations:
    branches: list[str] = field(default_factory=lambda: [])  # branch names (and patterns) it pushes to
    deleted: list[str] = field(default_factory=lambda: [])  # branches it deletes
    every: bool = False  # --all, --branches, --mirror
    other_refs: bool = False  # tags and other refs


def known(name: str) -> bool:
    return "$" not in name and "`" not in name


def refspecs(o: Opts) -> list[str]:
    """A push's refspecs: its operands after the remote (all of them when --repo names the remote)."""
    return o.operands if o.values.get("--repo") else o.operands[1:]


def branch_of(ref: str, where: list[str], ctx: GitContext) -> str | None:
    """The branch a ref names; None for a tag or another ref; the text itself when the hook can't read it. `where`:
    the -C, --git-dir and --work-tree words, which name the repo whose current branch HEAD is. A substitution
    (CURRENT) runs before the push does, in the call's own folder, so it gives that folder's branch."""
    if ref in ("HEAD", "@"):
        return ctx.current_branch(where) or ref
    if CURRENT.fullmatch(ref):
        return ctx.current_branch([]) or ref
    if ref.startswith("refs/heads/"):
        return ref[len("refs/heads/"):]
    return None if ref.startswith("refs/") else ref


def add_refspec(d: Destinations, spec: str, deleting: bool, where: list[str], ctx: GitContext) -> None:
    src, colon, dst = spec[1:].partition(":") if spec.startswith("+") else spec.partition(":")
    target = dst if colon and dst else src
    if not target:
        return
    branch = branch_of(target, where, ctx)
    if branch is None:
        d.other_refs = True
        return
    d.branches.append(branch)
    if deleting or (colon and not src):
        d.deleted.append(branch)


def destinations(where: list[str], o: Opts, ctx: GitContext) -> Destinations:
    d = Destinations(every=bool(o.flags & EVERY_BRANCH), other_refs="--tags" in o.flags)
    deleting = bool(o.flags & {"-d", "--delete"})
    specs = refspecs(o)
    for spec in specs:
        add_refspec(d, spec, deleting, where, ctx)
    if not specs and not (d.every or d.other_refs or deleting):
        current = ctx.current_branch(where)  # git push / git push origin: the current branch
        d.branches += [current] if current else []
    return d


def branch_matches(name: str, globs: list[str]) -> bool:
    return any(glob_regex(g, False).match(name) for g in globs)


# ---------------------------------------------------------------- the six checks


def force_push(git: GitCall, ctx: GitContext, allow: list[str]) -> bool:
    if git.sub != "push":
        return False
    o = read_opts(git.args, PUSH)
    return bool(o.flags & FORCE) or any(r.startswith("+") for r in refspecs(o))


def push_to_default_branch(git: GitCall, ctx: GitContext, allow: list[str]) -> bool:
    if git.sub != "push" or not ctx.default_branch:
        return False
    d = destinations(git.where, read_opts(git.args, PUSH), ctx)
    default = ctx.default_branch
    return d.every or any(known(b) and (b == default or glob_regex(b, False).match(default)) for b in d.branches)


def push_outside_kitchen_branches(git: GitCall, ctx: GitContext, allow: list[str]) -> bool:
    if git.sub != "push":
        return False
    d = destinations(git.where, read_opts(git.args, PUSH), ctx)
    allowed = allow or KITCHEN_BRANCHES
    return d.every or d.other_refs or any(known(b) and not branch_matches(b, allowed) for b in d.branches)


def delete_remote_branch(git: GitCall, ctx: GitContext, allow: list[str]) -> bool:
    if git.sub != "push":
        return False
    o = read_opts(git.args, PUSH)
    if o.flags & {"--mirror", "--prune"}:
        return True
    return any(not (known(b) and branch_matches(b, allow)) for b in destinations(git.where, o, ctx).deleted)


def no_verify(git: GitCall, ctx: GitContext, allow: list[str]) -> bool:
    if any(c.partition("=")[0].strip().lower() == "core.hookspath" for c in git.config):
        return True
    o = read_opts(git.args, {"commit": COMMIT, "push": PUSH}.get(git.sub, OTHER))
    return "--no-verify" in o.flags or (git.sub == "commit" and "-n" in o.flags)


def hard_reset(args: list[str]) -> bool:
    return "--hard" in read_opts(args, RESET).flags


def forced_clean(args: list[str]) -> bool:
    return bool(read_opts(args, CLEAN).flags & {"-f", "--force"})


def changing_stash(args: list[str]) -> bool:
    return not args or args[0] not in ("list", "show")


# git's subcommand: does it discard work, given these arguments? One that isn't here never does
DISCARDS: dict[str, Callable[[list[str]], bool]] = {
    "reset": hard_reset,
    "clean": forced_clean,
    "stash": changing_stash,
}


def discard_work(git: GitCall, ctx: GitContext, allow: list[str]) -> bool:
    discards = DISCARDS.get(git.sub)
    return discards is not None and discards(git.args)


BUILTINS: dict[str, Callable[[GitCall, GitContext, list[str]], bool]] = {
    "force-push": force_push,
    "push-to-default-branch": push_to_default_branch,
    "push-outside-kitchen-branches": push_outside_kitchen_branches,
    "delete-remote-branch": delete_remote_branch,
    "no-verify": no_verify,
    "discard-work": discard_work,
}
