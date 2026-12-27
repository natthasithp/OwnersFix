"""The settings, read from ownersfix.toml. Unknown keys and wrong types are an error: a typing mistake must not open a door."""
import re
import unicodedata

NAME = "ownersfix.toml"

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
    """max_files, max_lines   the largest change that may go in without a person
    protected              paths (globs) that need a person
    tests                  more paths that hold tests
    test_env               a pattern for the texts that say "a test is running" in your own code
    """

    KEYS = {"max_files": int, "max_lines": int, "protected": list, "tests": list, "test_env": str}

    def __init__(self, **kw):
        for k, v in kw.items():
            if k not in self.KEYS:
                raise ConfigError("unknown setting: %s" % k)
            if type(v) is not self.KEYS[k]:
                raise ConfigError("%s must be %s" % (k, self.KEYS[k].__name__))
        self.max_files, self.max_lines = kw.get("max_files", 10), kw.get("max_lines", 300)
        if self.max_files < 1 or self.max_lines < 1:
            raise ConfigError("max_files and max_lines must be at least 1")
        self._protected = [glob(p) for p in ALWAYS + tuple(_strings(kw.get("protected", []), "protected"))]
        self._tests = [glob(p) for p in TESTS + tuple(_strings(kw.get("tests", []), "tests"))]
        self.test_env = kw.get("test_env", "")
        try:
            re.compile(self.test_env)
        except re.error as e:
            raise ConfigError("test_env: not a pattern (%s)" % e) from e

    @classmethod
    def load(cls, data):
        """from the bytes or text of ownersfix.toml"""
        try:
            import tomllib
        except ImportError:                                  # Python 3.10; the rules alone never need it
            import tomli as tomllib
        try:
            return cls(**tomllib.loads(data.decode("utf-8") if isinstance(data, bytes) else data))
        except (tomllib.TOMLDecodeError, UnicodeDecodeError) as e:
            raise ConfigError("the settings cannot be read (%s)" % e) from e

    def is_protected(self, path):
        return any(g.match(fold(path)) for g in self._protected)

    def is_test(self, path):
        return any(g.match(fold(path)) for g in self._tests)
