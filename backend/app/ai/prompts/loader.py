"""Version-controlled prompt templates.

Prompts live as files under ``app/ai/prompts/<version>/``. A released version is never edited:
a behavioural change creates a new version directory. Loaded prompts are cached.
"""

import re
import secrets
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from app.core.config import PROMPTS_DIR

_VERSION_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,31}$")
NONCE_TOKEN = "{{NONCE}}"
MESSAGE_TOKEN = "{{MESSAGE}}"
REQUIRED_FILES = ("system.md", "text_task.md")


class PromptError(Exception):
    """A prompt version or template is missing or invalid. Raised at startup, never per request."""


@dataclass(frozen=True)
class PromptSet:
    version: str
    system: str
    text_task: str
    image_task: str | None = None


def _read(path: Path) -> str:
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        raise PromptError(f"prompt template is missing: {path.parent.name}/{path.name}") from None
    if not text.strip():
        raise PromptError(f"prompt template is empty: {path.parent.name}/{path.name}")
    return text


@lru_cache(maxsize=16)
def _load_cached(prompts_dir: Path, version: str) -> PromptSet:
    if not _VERSION_RE.match(version):
        raise PromptError("prompt version is not a valid directory name")
    directory = prompts_dir / version
    if not directory.is_dir():
        raise PromptError(f"prompt version '{version}' does not exist")
    system = _read(directory / "system.md")
    text_task = _read(directory / "text_task.md")
    for token in (NONCE_TOKEN, MESSAGE_TOKEN):
        if token not in text_task:
            raise PromptError(f"text_task.md must contain the {token} placeholder")
    image_path = directory / "image_task.md"
    image_task = _read(image_path) if image_path.exists() else None
    return PromptSet(version=version, system=system, text_task=text_task, image_task=image_task)


def load_prompts(version: str, prompts_dir: Path | None = None) -> PromptSet:
    """Load and validate a prompt version. Results are cached per directory and version."""
    return _load_cached(Path(prompts_dir or PROMPTS_DIR), version)


def new_nonce() -> str:
    return secrets.token_hex(8)


def render_text_task(prompts: PromptSet, message: str, nonce: str) -> str:
    """Fill the task template. The nonce is substituted first, so message text is never re-scanned.

    The nonce is random per request, so message text cannot forge the closing delimiter.
    """
    rendered = prompts.text_task.replace(NONCE_TOKEN, nonce)
    return rendered.replace(MESSAGE_TOKEN, message)
