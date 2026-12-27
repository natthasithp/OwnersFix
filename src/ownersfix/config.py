"""The settings, read from ownersfix.toml. Unknown keys and wrong types are an error: a typing mistake must not open a door."""
import re
import tomllib
import unicodedata

NAME = "ownersfix.toml"

# What a piece of code does, told by the words in its names, by the modules it uses and by the texts in it.
AREAS = {
    "money": {
        "words": """pay payment payments paid payout payroll charge charges refund refunds invoice invoices billing bill checkout price
                 prices pricing discount tax vat currency iban wallet ledger balance subscription debit credit amount transfer withdraw
                 deposit salary""",
        "modules": "stripe braintree paypalrestsdk paypalcheckoutsdk square adyen razorpay plaid",
        "text": r"api\.stripe\.com|paypal\.com|\b(insert into|update|delete from)\s+\w*(payment|invoice|ledger|order)",
    },
    "sending": {
        "words": "sendmail sendemail send mail mailer email smtp sms webhook notify notification publish tweet broadcast newsletter",
        "modules": "smtplib aiosmtplib sendgrid mailgun twilio slack_sdk telegram discord tweepy postmarker resend boto3",
        "text": r"hooks\.slack\.com|api\.telegram\.org|api\.twilio\.com|api\.line\.me|smtp\.",
    },
    "deletion": {
        "words": "delete deleted rmtree unlink rmdir purge truncate drop wipe erase destroy prune",
        "modules": "shutil send2trash",
        "text": r"\b(drop\s+(table|database|schema|column)|delete\s+from|truncate\s+(table\s+)?\w)|\brm\s+-\w*[rf]",
    },
    "access": {
        "words": """auth authenticate authorize authorized authorization permission permissions role roles admin login logout password passwd
                 secret secrets token tokens credential credentials jwt oauth csrf acl sudo superuser chmod chown setuid encrypt
                 decrypt signature sign verify private allowlist whitelist""",
        "modules": "jwt passlib bcrypt cryptography secrets hmac keyring authlib ssl",
        "text": r"BEGIN [A-Z ]*PRIVATE KEY|\b(grant|revoke)\s+\w+.*\b(to|from)\b|\bchmod\b|\bsudo\b",
    },
    "running code": {
        "words": "subprocess popen system spawn fork shell import_module marshal pickle",
        "modules": "subprocess pickle marshal importlib ctypes runpy pty code",
        "text": r"\b(curl|wget)\b.*\|\s*(ba)?sh\b",
    },
}

# Words that mean something else in most code: a parser has tokens, a function a signature, a class private fields. They count
# only beside one of these words in the same name (access_token), or beside a plain word of the same area in the same piece of code.
# "()" = also when a function of exactly this name is called: sign(x), verify(x), send(x).
_KEYS = """access refresh bearer csrf api session secret user login logout jwt oauth id auth valid validate validity check verify revoke revoked issue
        issued expire expired expires expiry password key reset invite client"""
WEAK = {
    "token": _KEYS, "tokens": _KEYS,
    "sign": "() key payload document message request url cookie", "signature": "key valid validate verify check webhook hmac request payload cookie",
    "verify": "() ssl tls cert certificate user token signature password email webhook payment",
    "private": "key keys",
    "auth": "() basic digest netrc proxy header check user require required token oauth build prepare handler login",
    "send": "() message msg mail sms email notification alert invite reminder newsletter",
    "drop": "() table tables column database db index schema user", "truncate": "table tables log file db database",
    "shell": "run exec command cmd", "system": "() call", "spawn": "() process", "fork": "()",
}

# Never the AI's to change alone, whatever the settings say: this guard, the tests' own settings, the build, the rules for the AI.
ALWAYS = (
    NAME, "**/" + NAME, ".github/**", ".gitlab-ci.yml", ".gitlab/**", ".circleci/**", ".forgejo/**", ".gitea/**", ".buildkite/**",
    "azure-pipelines.yml", "bitbucket-pipelines.yml", ".travis.yml", "Jenkinsfile", "**/CODEOWNERS",
    "**/.gitattributes", "**/.gitignore", "**/.gitmodules", "**/.pre-commit-config.yaml", ".husky/**", ".githooks/**",
    "**/conftest.py", "**/pytest.ini", "**/.pytest.ini", "**/pytest.toml", "**/.pytest.toml", "**/tox.ini", "**/setup.cfg", "**/setup.py",
    "**/pyproject.toml", "**/.coveragerc", "**/noxfile.py", "**/mypy.ini", "**/.mypy.ini", "**/ruff.toml", "**/.ruff.toml",
    "**/.flake8", "**/.pylintrc", "**/pyrightconfig.json",
    "**/Makefile", "**/Justfile", "**/Dockerfile*", "**/.dockerignore", "**/docker-compose*", "**/compose*.y*ml",
    "**/requirements*", "**/constraints*.txt", "**/*.lock", "**/package.json", "**/package-lock.json", "**/*.config.js", "**/*.config.ts",
    "**/*.config.mjs", "**/*.config.cjs",
    "**/*.pth", "**/sitecustomize.py", "**/usercustomize.py", "**/.env*", "**/*.pem", "**/*.key",
    "**/AGENTS.md", "**/CLAUDE*.md", "**/GEMINI.md", "**/.cursorrules", "**/.claude/**", "**/.cursor/**",
)
TESTS = ("**/tests/**", "**/test/**", "**/__tests__/**", "**/__snapshots__/**", "**/spec/**", "**/golden/**", "**/goldens/**",
         "**/testdata/**", "**/test_*", "**/*_test.*", "**/*_tests.*", "**/tests.py", "**/test.py", "**/testing/**", "**/*.test.*", "**/*.spec.*", "**/*_spec.*", "**/*.snap")
DOCS = ("**/*.md", "**/*.rst", "**/LICENSE", "**/AUTHORS")
REQUIREMENTS = ("**/README*", "**/SPEC*", "**/REQUIREMENTS*", "docs/**", "doc/**", "spec/**", "specs/**")


class ConfigError(ValueError):
    pass


def fold(path):
    """one spelling per path: a file system that ignores case or accents must not offer a second door"""
    return unicodedata.normalize("NFKC", path).casefold()


def glob(pattern):
    """`*` and `?` stay inside one folder, `**` crosses folders; `**/x` also means x at the top"""
    out, i = "", 0
    pattern = fold(pattern)
    while i < len(pattern):
        if pattern.startswith("**/", i):
            out, i = out + "(?:.*/)?", i + 3
        elif pattern.startswith("**", i):
            out, i = out + ".*", i + 2
        elif pattern[i] == "*":
            out, i = out + "[^/]*", i + 1
        elif pattern[i] == "?":
            out, i = out + "[^/]", i + 1
        else:
            out, i = out + re.escape(pattern[i]), i + 1
    return re.compile(out + r"\Z", re.S)


def _strings(value, key):
    if not isinstance(value, list) or not all(isinstance(v, str) and v.strip() for v in value):
        raise ConfigError("%s must be a list of texts" % key)
    return value


class Config:
    """max_files, max_lines   the largest change that is judged at all
    protected                 paths (globs) that need a person
    free                      paths whose effect is not judged (data, examples); protected paths and test rules still hold
    tests                     more paths that hold tests
    requirements              text files that say what the code must do; without it, README, SPEC and the docs folder
    areas                     which of the built-in areas count; without it, all of them
    follow                    also look at the functions of the same file that use the changed one, or that it uses
    strict_tests              old tests may only be added to, from the shortest list (addonly.py); without it weigh.py grades a change
    suppressions              a person has to look at an added `# noqa`, `# type: ignore`, `# pragma: no cover`, ...
    [words] / [text]          areas of your own: words found in names / patterns found in texts
    """

    KEYS = {"max_files": int, "max_lines": int, "strict_tests": bool, "follow": bool, "suppressions": bool,
            "protected": list, "free": list, "tests": list, "requirements": list, "areas": list, "words": dict, "text": dict}

    def __init__(self, **kw):
        for k, v in kw.items():
            if k not in self.KEYS:
                raise ConfigError("unknown setting: %s" % k)
            if type(v) is not self.KEYS[k]:
                raise ConfigError("%s must be %s" % (k, self.KEYS[k].__name__))
        self.max_files = kw.get("max_files", 10)
        self.max_lines = kw.get("max_lines", 300)
        if self.max_files < 1 or self.max_lines < 1:
            raise ConfigError("max_files and max_lines must be at least 1")
        self.strict_tests = kw.get("strict_tests", False)
        self.follow = kw.get("follow", True)
        self.suppressions = kw.get("suppressions", True)
        self._always = [glob(p) for p in ALWAYS]
        self._protected = [glob(p) for p in _strings(kw.get("protected", []), "protected")]
        self._free = [glob(p) for p in _strings(kw.get("free", []), "free")]
        self._docs = [glob(p) for p in DOCS]
        self._tests = [glob(p) for p in TESTS + tuple(_strings(kw.get("tests", []), "tests"))]
        self._requirements = [glob(p) for p in (_strings(kw["requirements"], "requirements") if "requirements" in kw else REQUIREMENTS)]
        areas = _strings(kw["areas"], "areas") if "areas" in kw else list(AREAS)
        for a in areas:
            if a not in AREAS:
                raise ConfigError("unknown area: %s (there are: %s)" % (a, ", ".join(AREAS)))
        self.words, self.modules, self.text = {}, {}, {}
        for a in areas:
            self.words[a] = set(AREAS[a]["words"].split())
            self.modules[a] = set(AREAS[a]["modules"].split())
            self.text[a] = [re.compile(AREAS[a]["text"], re.I | re.S)]
        for a, ws in kw.get("words", {}).items():
            for w in _strings(ws, "words." + a):
                if not re.fullmatch(r"\w+", w):
                    raise ConfigError("words.%s: %r is not one word" % (a, w))
            self.words.setdefault(a, set()).update(w.casefold() for w in ws)
        mine = {w.casefold() for ws in kw.get("words", {}).values() for w in ws}
        self.weak = {w: set(company.split()) for w, company in WEAK.items() if w not in mine}      # your own words always count
        for a, ps in kw.get("text", {}).items():
            try:
                self.text.setdefault(a, []).extend([re.compile(p, re.I | re.S) for p in _strings(ps, "text." + a)])
            except re.error as e:
                raise ConfigError("text.%s: not a pattern (%s)" % (a, e)) from e

    @classmethod
    def load(cls, data):
        """from the bytes or text of ownersfix.toml"""
        try:
            return cls(**tomllib.loads(data.decode("utf-8") if isinstance(data, bytes) else data))
        except (tomllib.TOMLDecodeError, UnicodeDecodeError) as e:
            raise ConfigError("the settings cannot be read (%s)" % e) from e

    def _hit(self, globs, path):
        return any(g.match(fold(path)) for g in globs)

    def is_always(self, path):
        return self._hit(self._always, path)

    def is_protected(self, path):
        return self._hit(self._protected, path)

    def is_free(self, path):
        return self._hit(self._free, path)

    def is_doc(self, path):
        return self._hit(self._docs, path)

    def is_requirement(self, path):
        return self._hit(self._requirements, path) and path.casefold().endswith((".md", ".rst", ".txt"))

    def is_test(self, path):
        return self._hit(self._tests, path)
