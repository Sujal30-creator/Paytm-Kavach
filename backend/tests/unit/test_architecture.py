"""Architecture rules, enforced by reading the source (AST). No application code is imported.

Phase 2 note: there is deliberately NO permanent test that "no payment code exists". It would
fail the day the approved Phase 2 work starts. That scope check is a manual review recorded in
docs/phase1-completion-checklist.md. The rules below stay valid in Phase 2.
"""

import ast
import re
import sys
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
        "app/schemas/anomaly.py",
        "app/schemas/protection_checks.py",
        "app/services/money.py",
        "app/services/extraction_postprocess.py",
        "app/repositories/base.py",
        "app/repositories/memory.py",
        "app/repositories/postgres.py",
        "app/repositories/postgres_payments.py",
        "app/repositories/payments.py",
        "app/ai/wire.py",
        # Phase 3 incident money paths (Task 12.1)
        "app/schemas/incident.py",
        "app/ai/draft_validation.py",
        "app/repositories/incidents.py",
        "app/repositories/postgres_incidents.py",
        "app/services/incident_service.py",
        "app/services/incidents/facts.py",
        "app/services/incidents/classify.py",
        "app/services/incidents/plan.py",
        "app/services/incidents/draft.py",
        "app/services/incidents/draft_templates.py",
        "app/services/incidents/guidance.py",
        "app/services/incidents/resources.py",
        "app/services/incidents/lifecycle.py",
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
    "sklearn",  # the deprecated PyPI alias; the approved package is scikit-learn
    "pandas",
    "google-generativeai",
    # Local ML is scikit-learn + NumPy only (docs/aiml-integration-corrections.md, AD-ML-1).
    "torch",
    "tensorflow",
    "keras",
    "transformers",
    "sentence-transformers",
    "onnxruntime",
    "scipy",  # a transitive dependency of scikit-learn, never imported or declared directly
}


def test_numpy_and_scikit_learn_are_used_only_by_the_local_ml_package():
    users = importers(("sklearn", "numpy", "scipy"))
    assert users, "the local ML package is expected to use scikit-learn and NumPy"
    assert all(u.startswith("app/ml/") for u in users), users
    assert not importers(("scipy",))


def test_no_external_ml_service_or_model_download_is_used():
    pattern = re.compile(r"huggingface|from_pretrained|hf_hub|sentence_transformers|openai")
    ml_files = [p for p in python_files(APP / "ml")]
    assert ml_files
    assert [rel(p) for p in ml_files if pattern.search(p.read_text("utf-8"))] == []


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


# ---- Phase 3 incident domain (Milestone 3.5, Task 12.1) ----------------------------------------

INCIDENT_PURE = APP / "services" / "incidents"
HTTP_AND_SDK = (
    "httpx",
    "requests",
    "urllib3",
    "aiohttp",
    "google",
    "openai",
    "fastapi",
    "starlette",
    "sqlalchemy",
    "asyncpg",
    "alembic",
)


def _imports_starting_with(path: Path, prefixes: tuple[str, ...]) -> set[str]:
    return {m for m in imports(path) if m == prefixes[0] or m.startswith(prefixes)}


def test_pure_incident_logic_imports_no_ai_web_database_or_http_client():
    files = python_files(INCIDENT_PURE)
    assert len(files) >= 8  # the whole package is scanned, not a hand-picked list
    banned = (*HTTP_AND_SDK, "app.ai", "app.api", "app.db", "app.repositories.postgres")
    for path in files:
        found = {m for m in imports(path) if m.startswith(banned)}
        assert found == set(), (rel(path), found)


def test_the_incident_schemas_import_only_the_standard_library_pydantic_and_app_schemas():
    allowed_roots = set(sys.stdlib_module_names) | {"pydantic", "app"}
    for path in [APP / "schemas" / "incident.py", *python_files(INCIDENT_PURE)]:
        roots = {m.split(".")[0] for m in imports(path)}
        assert roots <= allowed_roots, (rel(path), roots - allowed_roots)
    assert not any(
        m.startswith(("app.ai", "app.db", "app.api", "app.services"))
        for m in imports(APP / "schemas" / "incident.py")
    )


def test_the_incident_domain_reaches_ai_only_through_the_provider_boundary():
    # Services and the API never import a vendor SDK module or a concrete provider. Only the
    # application factory (create_app) may name them, and the Gemini module only lazily.
    concrete = ("app.ai.gemini", "app.ai.mock")
    outside_ai = [
        p for p in python_files(APP) if rel(p).startswith("app/") and "/ai/" not in rel(p)
    ]
    importing = {rel(p) for p in outside_ai if any(m.startswith(concrete) for m in imports(p))}
    assert importing <= {"app/main.py"}, importing
    sdk = {rel(p) for p in python_files(APP) if _imports_starting_with(p, ("google", "openai"))}
    assert sdk == {"app/ai/gemini.py"}


def test_incident_services_and_repositories_never_import_the_api_layer_or_each_others_drivers():
    for name in ("app/services/incident_service.py", "app/services/incident_drafting.py"):
        found = {m for m in imports(BACKEND / name) if m.startswith(("app.api", "app.db"))}
        assert found == set(), (name, found)
    for path in python_files(APP / "repositories"):
        assert not any(m.startswith(("app.api", "app.services")) for m in imports(path)), rel(path)


def test_database_access_for_incidents_stays_in_the_repository_modules():
    drivers = importers(("sqlalchemy", "asyncpg"))
    assert "app/services/incident_service.py" not in drivers
    assert "app/repositories/incidents.py" not in drivers  # the contract and memory store
    assert "app/repositories/postgres_incidents.py" in drivers


def test_the_incident_domain_adds_no_runtime_dependency():
    data = tomllib.loads((BACKEND / "pyproject.toml").read_text("utf-8"))
    names = {
        re.split(r"[<>=!~\[ ;]", dep, maxsplit=1)[0].lower().replace("_", "-")
        for dep in data["project"]["dependencies"]
    }
    assert names == {
        "fastapi",
        "uvicorn",
        "pydantic",
        "pydantic-settings",
        "google-genai",
        "pillow",
        "python-multipart",
        "sqlalchemy",
        "asyncpg",
        "alembic",
        "scikit-learn",
        "numpy",
    }  # base ten plus scikit-learn and numpy: approved local ML (AD-ML-1, brought forward)
