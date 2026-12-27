"""Reads two commits. Nothing of the repository is run, imported or checked out: only git objects are read."""
import os
import subprocess


class GitError(RuntimeError):
    pass


class Repo:
    def __init__(self, path="."):
        self.path = path
        self.env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_") or k in ("GIT_DIR", "GIT_CEILING_DIRECTORIES")}
        self.env.update(GIT_NO_REPLACE_OBJECTS="1", GIT_GRAFT_FILE=os.devnull, GIT_OPTIONAL_LOCKS="0", GIT_TERMINAL_PROMPT="0", LC_ALL="C")

    def git(self, *args, ok=(0,)):
        p = subprocess.run(["git", "-c", "core.fsmonitor=false", "-c", "core.quotePath=false", "-C", self.path, *args],
                           capture_output=True, env=self.env, timeout=120, stdin=subprocess.DEVNULL)
        if p.returncode not in ok:
            raise GitError("git %s: %s" % (args[0], p.stderr.decode("utf-8", "replace").strip()[:200]))
        return p.stdout

    def commit(self, name):
        if not name or name.startswith("-"):
            raise GitError("not a commit: %r" % name)
        return self.git("rev-parse", "--verify", "--end-of-options", name + "^{commit}").decode().strip()

    def merge_base(self, a, b):
        got = self.git("merge-base", "--all", a, b).decode().split()
        if len(got) != 1:
            raise GitError("%d common points between the two commits, one is needed" % len(got))
        return got[0]

    def dirty(self):
        """uncommitted and untracked files, and files git was told not to look at"""
        for e in self.git("ls-files", "-v", "-z").split(b"\0"):
            if e and (e[:1].islower() or e[:1] == b"S"):
                return [e[2:].decode("utf-8", "replace")]
        out = self.git("status", "--porcelain", "-z", "--untracked-files=all", "--no-renames", "--ignore-submodules=none")
        return [e[3:].decode("utf-8", "replace") for e in out.split(b"\0") if e]

    def files(self, commit):
        return [p.decode("utf-8") for p in self.git("ls-tree", "-r", "-z", "--name-only", "--full-tree", commit).split(b"\0") if p]

    def changes(self, base, head):
        """[(path, old mode, new mode, old blob, new blob, kind)]"""
        parts = self.git("diff-tree", "-r", "-z", "--raw", "--ignore-submodules=none", "--no-renames", "--no-abbrev", "--full-index", base, head).split(b"\0")
        out = []
        for meta, path in zip(parts[0::2], parts[1::2]):
            old_mode, new_mode, old, new, kind = meta.decode().lstrip(":").split()
            out.append((path.decode("utf-8"), old_mode, new_mode, old, new, kind))
        return out

    def lines(self, base, head):
        """added plus removed lines"""
        total = 0
        for e in self.git("diff-tree", "-r", "-z", "--numstat", "--ignore-submodules=none", "--no-renames", "--text", "--no-ext-diff", "--no-textconv", base, head).split(b"\0"):
            if e:
                a, d, _ = e.split(b"\t", 2)
                total += int(a) + int(d)
        return total

    def blob(self, sha):
        return self.git("cat-file", "blob", sha)

    def imports(self, commit, name):
        """does any file of the commit import this module?"""
        return bool(self.git("grep", "-l", "-E", "-e", r"^[[:space:]]*(import|from)[[:space:]]+%s([^[:alnum:]_]|$)" % name, commit, "--", "*.py", ok=(0, 1)))

    def show(self, commit, path):
        """the bytes of a file in a commit, None when it is not there"""
        for e in self.git("ls-tree", "-z", "--full-tree", commit, "--", ":(literal)" + path).split(b"\0"):
            if e:
                _, kind, sha = e.split(b"\t")[0].decode().split()
                if kind != "blob":
                    raise GitError("%s is not a file" % path)
                return self.blob(sha)
        return None
