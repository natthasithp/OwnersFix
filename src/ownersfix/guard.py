"""Judges one change: may this fix go in without a person?"""
import dataclasses

from . import rules
from .config import NAME, Config, ConfigError
from .gitread import Repo

PASS, REFUSED, UNSURE, ASK = "pass", "refused", "cannot judge", "ask a person"
CODES = {PASS: 0, REFUSED: 1, UNSURE: 2, ASK: 3}


@dataclasses.dataclass(frozen=True)
class Finding:
    kind: str            # REFUSED, ASK or UNSURE
    path: str
    reason: str


@dataclasses.dataclass(frozen=True)
class Verdict:
    findings: tuple = ()
    files: tuple = ()
    base: str = ""
    head: str = ""
    judged: bool = False     # set only at the very end of a complete judgement

    @property
    def status(self):
        kinds = {f.kind for f in self.findings}
        if not self.judged or UNSURE in kinds:
            return REFUSED if REFUSED in kinds else UNSURE
        return REFUSED if REFUSED in kinds else ASK if kinds else PASS

    @property
    def ok(self):
        return self.status == PASS

    @property
    def exit_code(self):
        return CODES[self.status]

    def as_dict(self):
        return {"status": self.status, "ok": self.ok, "base": self.base, "head": self.head, "files": list(self.files),
                "findings": [dataclasses.asdict(f) for f in self.findings]}


def judge(repo, base, head, config):
    found, changes, tracked = [], repo.changes(base, head), repo.files(base)
    if not changes:
        found.append(Finding(REFUSED, "", "nothing changed, so there is no fix to judge"))
    if len(changes) > config.max_files:
        found.append(Finding(ASK, "", "%d files changed, more than max_files = %d" % (len(changes), config.max_files)))
    lines = repo.lines(base, head)
    if lines > config.max_lines:
        found.append(Finding(ASK, "", "%d lines changed, more than max_lines = %d" % (lines, config.max_lines)))
    rules.settings(config.test_env)
    texts = {}
    for path, old_mode, new_mode, old, new, kind in changes:
        if kind not in "AMD" or not {old_mode, new_mode} <= {"000000", "100644", "100755"}:
            found.append(Finding(REFUSED, path, "a link, a submodule or a change of the file's type"))
            continue
        if config.is_protected(path):
            found.append(Finding(ASK, path, "protected path"))
        if kind == "M" and old_mode != new_mode:
            found.append(Finding(ASK, path, "the file's permissions changed"))
        try:
            text = [None if k == kind else repo.blob(sha) for k, sha in (("A", old), ("D", new))]
            texts[path] = [t if t is None else t.decode("utf-8") if path.endswith(".py") else t.decode("utf-8", "replace") for t in text]
        except Exception as e:                               # noqa: BLE001 - a file that cannot be judged is not a pass
            found.append(Finding(UNSURE, path, "%s: %s" % (type(e).__name__, str(e)[:160])))
    follow = rules.Follow(texts, config.is_test, tracked)
    for path, (old, new) in texts.items():
        try:
            why = rules.judge(path, old, new, config.is_test(path), follow.not_plain, tracked, follow=follow)
        except Exception as e:                               # noqa: BLE001
            found.append(Finding(UNSURE, path, "%s: %s" % (type(e).__name__, str(e)[:160])))
            continue
        if why:
            found.append(Finding(REFUSED, path, why))
    return Verdict(tuple(found), tuple(c[0] for c in changes), base, head, True)


def check(repo=".", base="origin/main", head="HEAD", config=None):
    """Judge everything that `head` changed since it left `base`. Never raises: what cannot be judged is not a pass.

    config: a Config, or None = ownersfix.toml of the BASE commit, so a change cannot bring its own rules."""
    try:
        r = Repo(repo)
        b, h = r.commit(base), r.commit(head)
        point = r.merge_base(b, h)
        if config is None:
            raw = r.show(b, NAME)
            config = Config.load(raw) if raw is not None else Config()
        elif not isinstance(config, Config):
            raise ConfigError("config must be a Config")
        if head == "HEAD":
            left = r.dirty()
            if left:
                return Verdict((Finding(REFUSED, left[0], "not committed, so not judged (%d file(s)): commit or remove" % len(left)),),
                               (), point, h, True)
        return judge(r, point, h, config)
    except Exception as e:                                  # noqa: BLE001 - any doubt or crash is a refusal
        return Verdict((Finding(UNSURE, "", "%s: %s" % (type(e).__name__, str(e)[:200])),))
