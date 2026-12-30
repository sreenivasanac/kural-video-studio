"""Rules about the repository itself that no single module can check."""

import ast
import ipaddress
import json
import re
import subprocess

import pytest
from vulture import Vulture

from lucid_api.main import create_app
from lucid_core.config import REPO_ROOT

# (package, packages it must never import)
LAYERS = [
    ("lucid_pacing", {"lucid_core", "lucid_api", "lucid_worker", "fastapi", "sqlalchemy"}),
    ("lucid_core", {"lucid_api", "lucid_worker", "fastapi"}),
    ("lucid_worker", {"lucid_api", "fastapi"}),
]
BANNED = {
    "speechSynthesis": "the browser's robot voice",
    '--cookies-from-browser", ""': "yt-dlp would still open a browser profile",
    "JBFqnCBsd6RMkjVDRZzb": "a voice ElevenLabs is retiring",
}
SECRETS = re.compile(
    r"AIza[\w-]{35}|sk-(?![\w-]*test)[\w-]{24,}|gh[pousr]_\w{36}|AKIA[0-9A-Z]{16}|xox[abp]-[\w-]{20,}"
    r"|-----BEGIN [A-Z ]*PRIVATE KEY-----"
)
ADDRESS = re.compile(r"(?<![\w./-])(?:\d{1,3}\.){3}\d{1,3}(?![\w.-])")


def tracked(*patterns: str) -> list:
    """Files git has or would add, read as text. Pictures and sounds are skipped."""
    names = subprocess.check_output(
        ["git", "ls-files", "--cached", "--others", "--exclude-standard", "--", *patterns],
        cwd=REPO_ROOT, text=True,
    ).split("\n")  # fmt: skip
    found = []
    for name in filter(None, names):
        path = REPO_ROOT / name
        try:
            found.append((name, path.read_text()))
        except (UnicodeDecodeError, FileNotFoundError):
            continue
    assert found, f"nothing matches {patterns}"
    return found


@pytest.mark.parametrize(("package", "banned"), LAYERS, ids=[name for name, _ in LAYERS])
def test_layers_only_import_downwards(package, banned):
    for name, text in tracked(f"backend/{package}/**.py"):
        for node in ast.walk(ast.parse(text)):
            modules = []
            if isinstance(node, ast.Import):
                modules = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom):
                modules = [node.module or ""]
            wrong = {module.split(".")[0] for module in modules} & banned
            assert not wrong, f"{name}:{node.lineno} imports {wrong}"


def test_banned_things_stay_out_of_the_code():
    for name, text in tracked("backend/lucid_*", "apps/*/src", "packages/*/src", "apps/web/public"):
        for needle, why in BANNED.items():
            assert needle not in text, f"{name} uses {needle}: {why}"


def test_the_api_description_is_up_to_date():
    saved = (REPO_ROOT / "packages/shared-types/openapi.json").read_text()
    fresh = json.dumps(create_app().openapi(), indent=2, ensure_ascii=False) + "\n"
    assert saved == fresh, "Run `pnpm types` after changing a route."


def test_no_secret_or_server_address_is_tracked():
    for name, text in tracked():
        if name.endswith(("uv.lock", "pnpm-lock.yaml")):
            continue
        # Never print what was found: a test log is one more place it would leak to.
        leaked = bool(SECRETS.search(text))
        assert not leaked, f"{name} seems to hold a secret"
        if name.endswith((".html", ".svg")):
            continue  # drawing coordinates look like addresses
        for address in set(ADDRESS.findall(text)):
            try:
                public = ipaddress.ip_address(address).is_global
            except ValueError:
                continue
            assert not public, f"{name} holds a public server address"


def test_no_function_class_or_import_is_left_unused():
    """Variables are left out: most are fields that a browser or the database reads."""
    scan = Vulture(
        ignore_decorators=["@router.*", "@app.*", "@event.*", "@pytest.fixture*", "@*validator*"]
    )
    backend = REPO_ROOT / "backend"
    scan.scavenge(
        [backend, REPO_ROOT / "apps/web/e2e"],
        exclude=["*/.venv/*", str(backend / "alembic/*"), str(backend / "data/*")],
    )
    found = scan.get_unused_code(min_confidence=60)
    assert scan.exit_code == 0 or found, "a file couldn't be read"
    unused = [item.get_report() for item in found if item.typ not in ("variable", "attribute")]
    assert not unused, "\n".join(unused)
