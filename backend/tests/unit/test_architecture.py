"""Architecture rules, enforced by reading the source (AST). No application code is imported.

Phase 2 note: there is deliberately NO permanent test that "no payment code exists". It would
fail the day the approved Phase 2 work starts. That scope check is a manual review recorded in
docs/phase1-completion-checklist.md. The rules below stay valid in Phase 2.
"""

import ast
import tomllib
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parents[2]
APP = BACKEND / "app"
REPO = BACKEND.parent


def python_files(root: Path) -> list[Path]:
    return sorted(p for p in root.rglob("*.py") if "__pycache__" not in p.parts)


def imports(path: Path) -> set[str]:
    """Absolute module names imported by a file (``from a.b import c`` gives ``a.b``)."""
    names: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text("utf-8"))):
        if isinstance(node, ast.Import):
            names.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            names.add(node.module)
    return names


def rel(path: Path) -> str:
    return path.relative_to(BACKEND).as_posix()


def importers(prefixes: tuple[str, ...], root: Path = APP) -> set[str]:
    found = set()
    for path in python_files(root):
        if any(m == p or m.startswith(p + ".") for m in imports(path) for p in prefixes):
            found.add(rel(path))
    return found


def test_only_the_gemini_module_imports_the_google_sdk():
    assert importers(("google",)) == {"app/ai/gemini.py"}


def test_only_database_modules_import_sqlalchemy_and_asyncpg():
    allowed = {
        "app/db/engine.py",
        "app/db/models.py",
        "app/repositories/postgres.py",
        "app/repositories/postgres_payments.py",
        "app/repositories/postgres_incidents.py",
    }
    assert importers(("sqlalchemy", "asyncpg")) == allowed


def test_alembic_is_confined_to_the_migration_environment():
    assert importers(("alembic",), APP) == set()
    assert importers(("alembic",), BACKEND / "alembic") <= {
        "alembic/env.py",
        "alembic/versions/0001_create_analysis_records.py",
        "alembic/versions/0002_create_payment_tables.py",
        "alembic/versions/0003_restrict_application_table_privileges.py",
        "alembic/versions/0004_create_incidents.py",
    }


def test_pillow_is_confined_to_the_image_module():
    assert importers(("PIL",)) == {"app/services/image_input.py"}


@pytest.mark.parametrize("layer", ["services", "schemas", "repositories", "db", "ai", "core"])
def test_lower_layers_do_not_import_the_web_framework(layer):
    # Only the API layer and the HTTP plumbing in core (middleware, handlers) may use FastAPI.
    web_core = {"app/core/error_handlers.py", "app/core/middleware.py"}
    found = importers(("fastapi", "starlette"), APP / layer) - web_core
    assert found == set(), found


FORBIDDEN_FROM = {
    "ai": ("app.services", "app.repositories", "app.api", "app.db"),
    "repositories": ("app.services", "app.api", "app.ai"),
    "schemas": ("app.services", "app.repositories", "app.api", "app.ai", "app.db"),
    "services": ("app.api",),
    "db": ("app.services", "app.api", "app.repositories", "app.ai"),
    "core": ("app.services", "app.api", "app.repositories", "app.ai"),
}


@pytest.mark.parametrize("layer", sorted(FORBIDDEN_FROM))
def test_dependency_direction_is_respected(layer):
    # The only upward references are the typed seams listed here.
    allowed = {
        "core": {"app/core/container.py", "app/core/limits.py"},  # container types, limits
    }.get(layer, set())
    bad = {
        rel(p)
        for p in python_files(APP / layer)
        if any(m == f or m.startswith(f + ".") for m in imports(p) for f in FORBIDDEN_FROM[layer])
        and rel(p) not in allowed
    }
    assert bad == set(), bad


def test_ai_providers_do_not_import_the_application_services_or_storage():
    for path in python_files(APP / "ai"):
        assert not any(
            m.startswith(("app.services", "app.repositories", "app.api")) for m in imports(path)
        ), rel(path)


def test_the_model_has_no_tools_or_function_calling_path():
    source = (APP / "ai" / "gemini.py").read_text("utf-8")
    tree = ast.parse(source)
    keywords = {
        kw.arg for node in ast.walk(tree) if isinstance(node, ast.Call) for kw in node.keywords
    }
    assert not keywords & {"tools", "tool_config", "automatic_function_calling"}
    assert "Tool(" not in source and "FunctionDeclaration" not in source


MONEY_WORDS = {"amount", "amounts", "money", "price", "balance", "fee", "due", "paid"}


def annotation_has_float(node: ast.AST) -> bool:
    return any(isinstance(n, ast.Name) and n.id == "float" for n in ast.walk(node))


def test_no_float_annotation_on_a_money_field():
    offenders = []
    for path in python_files(APP):
        for node in ast.walk(ast.parse(path.read_text("utf-8"))):
            targets: list[tuple[str, ast.AST]] = []
            if isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
                targets.append((node.target.id, node.annotation))
            elif isinstance(node, ast.arg) and node.annotation is not None:
                targets.append((node.arg, node.annotation))
            for name, annotation in targets:
                if MONEY_WORDS & set(name.lower().split("_")) and annotation_has_float(annotation):
                    offenders.append(f"{rel(path)}:{name}")
    assert offenders == []


@pytest.mark.parametrize(
    "path",
    [
        "app/schemas/analysis.py",
        "app/services/money.py",
        "app/services/extraction_postprocess.py",
        "app/repositories/base.py",
        "app/repositories/memory.py",
        "app/repositories/postgres.py",
        "app/repositories/postgres_payments.py",
        "app/repositories/payments.py",
        "app/ai/wire.py",
    ],
)
def test_money_handling_modules_never_use_float(path):
    """``float`` may appear only as the type in an ``isinstance`` guard that rejects floats."""
    tree = ast.parse((BACKEND / path).read_text("utf-8"))
    guarded = {
        id(arg)
        for node in ast.walk(tree)
        if isinstance(node, ast.Call) and getattr(node.func, "id", "") == "isinstance"
        for arg in ast.walk(node)
    }
    uses = [
        n
        for n in ast.walk(tree)
        if isinstance(n, ast.Name) and n.id == "float" and id(n) not in guarded
    ]
    assert uses == []


def test_no_hardcoded_model_identifiers_or_keys_in_application_code():
    import re

    pattern = re.compile(r"gemini-\d|gpt-\d|AIza[0-9A-Za-z_-]{10,}|sk-[A-Za-z0-9]{10,}")
    hits = [rel(p) for p in python_files(APP) if pattern.search(p.read_text("utf-8"))]
    assert hits == []


FORBIDDEN_PACKAGES = {
    "langchain",
    "langgraph",
    "redis",
    "celery",
    "chromadb",
    "pinecone",
    "faiss",
    "weaviate",
    "openai",
    "scikit-learn",
    "sklearn",
    "pandas",
    "numpy",
    "google-generativeai",
}


def test_pyproject_adds_no_forbidden_dependency():
    data = tomllib.loads((BACKEND / "pyproject.toml").read_text("utf-8"))
    declared = list(data["project"]["dependencies"]) + [
        d for group in data.get("dependency-groups", {}).values() for d in group
    ]
    names = {
        d.split("[")[0].split(">")[0].split("=")[0].split("<")[0].split("~")[0].strip().lower()
        for d in declared
    }
    assert names & FORBIDDEN_PACKAGES == set()
    assert {"fastapi", "pydantic", "sqlalchemy", "asyncpg", "alembic", "google-genai"} <= names


def test_there_is_no_independent_requirements_file():
    assert not list(REPO.glob("**/requirements*.txt")) or all(
        ".venv" in p.parts or "node_modules" in p.parts for p in REPO.glob("**/requirements*.txt")
    )
    assert (BACKEND / "uv.lock").exists()


def test_the_env_file_is_ignored_and_the_example_holds_no_secret():
    ignore = (REPO / ".gitignore").read_text("utf-8")
    assert ".env" in ignore and "backend/artifacts/" in ignore
    example = (BACKEND / ".env.example").read_text("utf-8")
    for line in example.splitlines():
        if line.startswith(("GEMINI_API_KEY=", "DATABASE_URL=", "GEMINI_MODEL=")):
            assert line.split("=", 1)[1].strip() == "", line
