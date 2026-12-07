"""Rules that keep the layers apart. Each has been seen to fail."""

import ast
import os
import subprocess
import sys
from pathlib import Path

import pytest

SRC = Path(__file__).parent.parent / "src" / "api"
MODULES = sorted(SRC.rglob("*.py"))
FEATURES = sorted(path.parent for path in SRC.glob("*/__init__.py"))

# In a feature package, everything except its routes and schemas is business
# logic. Business logic may import the standard library and other business
# logic, and nothing else.
HTTP_SIDE = {"router.py", "schemas.py", "__init__.py"}
DOMAIN = [
    SRC / "domain.py",
    *(p for f in FEATURES for p in sorted(f.glob("*.py")) if p.name not in HTTP_SIDE),
]
DYNAMIC_IMPORTS = {"__import__", "importlib.import_module", "import_module"}


def module_name(path: Path) -> str:
    parts = path.relative_to(SRC.parent).with_suffix("").parts
    if parts[-1] == "__init__":
        parts = parts[:-1]
    return ".".join(parts)


def imported(path: Path) -> set[str]:
    """Return the absolute names of everything a module imports."""
    package = module_name(path).split(".")
    if path.name != "__init__.py":
        package = package[:-1]
    names: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text())):
        if isinstance(node, ast.Import):
            names.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            base: list[str] = []
            if node.level:
                base = package[: len(package) - (node.level - 1)]
            if node.module:
                base = [*base, node.module]
            prefix = ".".join(base)
            names.add(prefix)
            names.update(f"{prefix}.{alias.name}" for alias in node.names)
    return names


def calls(path: Path) -> list[tuple[int, str, ast.Call]]:
    tree = ast.parse(path.read_text())
    return [
        (node.lineno, ast.unparse(node.func), node)
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
    ]


def is_business_logic(name: str) -> bool:
    return (
        name in {"api", "api.domain"}
        or any(name.startswith(module_name(path)) for path in DOMAIN)
        or any(name == module_name(feature / "__init__.py") for feature in FEATURES)
    )


@pytest.mark.parametrize("path", DOMAIN, ids=lambda path: str(path.relative_to(SRC)))
def test_business_logic_knows_nothing_about_http_or_the_sdk(path: Path) -> None:
    for name in imported(path):
        top = name.split(".")[0]
        if top == "api":
            assert is_business_logic(name), f"{path.name} imports {name}"
        else:
            assert top in sys.stdlib_module_names, f"{path.name} imports {name}"
    dynamic = [called for _, called, _ in calls(path) if called in DYNAMIC_IMPORTS]
    assert dynamic == [], f"{path.name} imports dynamically"


@pytest.mark.parametrize("feature", FEATURES, ids=lambda path: path.name)
def test_every_feature_keeps_its_business_logic_apart(feature: Path) -> None:
    assert (feature / "service.py").exists(), f"{feature.name} has no service.py"
    assert (feature / "router.py").exists(), f"{feature.name} has no router.py"


def test_there_is_business_logic_to_check() -> None:
    assert len(FEATURES) >= 1
    assert len(DOMAIN) >= 2


@pytest.mark.parametrize("path", MODULES, ids=lambda path: str(path.relative_to(SRC)))
def test_only_the_config_module_reads_the_environment(path: Path) -> None:
    if path == SRC / "config.py":
        return
    reads = {"environ", "environb", "getenv", "getenvb", "expandvars", "putenv"}
    for node in ast.walk(ast.parse(path.read_text())):
        if isinstance(node, ast.Attribute):
            assert node.attr not in reads, f"{path.name}:{node.lineno} reads the environment"
        if isinstance(node, ast.ImportFrom) and node.module in {"os", "os.path"}:
            used = {alias.name for alias in node.names} & reads
            assert used == set(), f"{path.name}:{node.lineno} imports {sorted(used)}"
        if isinstance(node, ast.Constant) and node.value in reads:
            pytest.fail(f"{path.name}:{node.lineno} names {node.value!r}")
    names = imported(path)
    assert "pydantic_settings" not in names
    if path.name != "main.py":
        assert "api.config.Settings" not in names or path.name == "__main__.py"


def test_importing_the_app_reads_no_settings_and_creates_no_client() -> None:
    """With no secret key set, importing every module still succeeds."""
    names = [module_name(path) for path in MODULES if path.name != "__main__.py"]
    environment = {key: value for key, value in os.environ.items() if key != "FS_SECRET_KEY"}
    code = (
        "import farthershore_backend\n"
        "def refuse(*a, **k): raise SystemExit('a client was created at import')\n"
        "farthershore_backend.Client.__init__ = refuse\n"
        f"import {', '.join(names)}\n"
    )
    result = subprocess.run(
        [sys.executable, "-W", "error", "-c", code],
        env=environment,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr[-400:]


@pytest.mark.parametrize("path", MODULES, ids=lambda path: str(path.relative_to(SRC)))
def test_logging_is_structured(path: Path) -> None:
    levels = {"debug", "info", "warning", "error", "exception", "critical", "log"}
    banned = {"print", "logging.basicConfig", "basicConfig", "sys.stdout.write", "sys.stderr.write"}
    for line, called, node in calls(path):
        assert called not in banned, f"{path.name}:{line} calls {called}"
        owner, _, method = called.rpartition(".")
        if method not in levels or not owner:
            continue
        # Root-logger calls bypass the named logger; values belong in `extra`.
        assert owner != "logging", f"{path.name}:{line} logs to the root logger"
        position, expected = 0, 1
        if method == "log":
            position, expected = 1, 2
        message = node.args[min(position, len(node.args) - 1)]
        assert isinstance(message, ast.Constant) and isinstance(message.value, str), (
            f"{path.name}:{line} builds its message from values; pass them as extra"
        )
        assert len(node.args) == expected, (
            f"{path.name}:{line} formats values into the message; pass them as extra"
        )


TESTS = Path(__file__).parent
PYTHON_FILES = [*MODULES, *sorted(TESTS.rglob("*.py"))]


def conditional_expressions(source: str) -> list[int]:
    """Return the line of every ``a if b else c`` in the source."""
    return [node.lineno for node in ast.walk(ast.parse(source)) if isinstance(node, ast.IfExp)]


@pytest.mark.parametrize("path", PYTHON_FILES, ids=lambda path: path.name)
def test_no_conditional_expressions(path: Path) -> None:
    # An if statement names each branch; a conditional expression hides one.
    lines = conditional_expressions(path.read_text())
    assert not lines, f"{path.name} uses a conditional expression on lines {lines}"


def test_the_structure_check_sees_a_conditional_expression() -> None:
    assert conditional_expressions("value = 1 if ready else 2\n") == [1]
