"""The exact HTTP operations the application exposes. One source of truth for contract tests.

The MVP (Phases 1–3) had 14 operations. The local ML protection checks (Features 1–5,
architecture decision in docs/aiml-integration-corrections.md) add five more, for 19.
There is still no operation that lists, searches or deletes analyses.
"""

PREFIX = "/api/v1"

MVP_OPERATIONS = frozenset(
    {
        ("GET", "/health"),
        ("GET", f"{PREFIX}/health/ready"),
        ("POST", f"{PREFIX}/analysis/text"),
        ("POST", f"{PREFIX}/analysis/image"),
        ("GET", f"{PREFIX}/analysis/{{analysis_id}}"),
        ("POST", f"{PREFIX}/analysis/{{analysis_id}}/confirm"),
        ("POST", f"{PREFIX}/payments/assess"),
        ("GET", f"{PREFIX}/payments/assessments/{{assessment_id}}"),
        ("GET", f"{PREFIX}/demo/merchants"),
        ("POST", f"{PREFIX}/protection/plan"),
        ("POST", f"{PREFIX}/incidents"),
        ("GET", f"{PREFIX}/incidents/{{incident_id}}"),
        ("PATCH", f"{PREFIX}/incidents/{{incident_id}}"),
        ("POST", f"{PREFIX}/incidents/{{incident_id}}/draft"),
    }
)

ML_OPERATIONS = frozenset(
    {
        ("POST", f"{PREFIX}/analysis/semantic-match"),
        ("GET", f"{PREFIX}/demo/profiles"),
        ("POST", f"{PREFIX}/payments/anomaly"),
        ("POST", f"{PREFIX}/payments/impersonation-check"),
        ("POST", f"{PREFIX}/payments/intent-check"),
    }
)

ALL_OPERATIONS = MVP_OPERATIONS | ML_OPERATIONS

ANALYSIS_PATHS = sorted(
    {
        f"{PREFIX}/analysis/image",
        f"{PREFIX}/analysis/semantic-match",
        f"{PREFIX}/analysis/text",
        f"{PREFIX}/analysis/{{analysis_id}}",
        f"{PREFIX}/analysis/{{analysis_id}}/confirm",
    }
)


def operations_of(schema: dict) -> set[tuple[str, str]]:
    methods = {"get", "post", "put", "patch", "delete", "head", "options", "trace"}
    return {
        (method.upper(), path)
        for path, item in schema["paths"].items()
        for method in item
        if method in methods
    }
