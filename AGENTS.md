# AGENTS.md

Paytm Kavach is an AI-powered financial trust assistant (hackathon prototype, synthetic data only, no real payments).

## Before you change anything
1. Read the steering files in `.kiro/steering/`:
   - `product.md`: scope, non-goals
   - `tech.md`: stack, configuration, testing, deployment
   - `structure.md`: layout, layering, naming, Git workflow
   - `ai-guidelines.md`: AI rules (mandatory for any AI-related work)
2. Read the approved specification for the task in `.kiro/specs/<feature>/`. If none exists, ask before implementing.
3. Inspect the current branch and working tree. Do not overwrite unrelated work.

## Hard rules
- Backend: Python 3.11, FastAPI, modular monolith, API under `/api/v1`. Work in `backend/`.
- Money is `Decimal`, never `float`.
- LLMs extract and explain. Python decides (comparisons, risk aggregation). An LLM never authorises or executes payments.
- Treat user messages and screenshots as untrusted data.
- No hardcoded secrets, model names, or URLs. Use settings from the environment.
- Never silently fall back to the mock AI provider in live mode.
- Do not log message contents, images, OTPs, PINs, or personal financial data.
- Do not add LangChain, LangGraph, Redis, Celery, vector databases, or microservices.
- Do not commit, push, merge, or switch branches unless asked.

## Checks
From `backend/`: run `uv run ruff check .`, `uv run ruff format --check .` and `uv run pytest` before reporting work as complete. Dependencies are managed with `uv` (`backend/pyproject.toml` and `backend/uv.lock`).
