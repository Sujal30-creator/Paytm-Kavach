"""FastAPI dependencies. Tests override these through ``app.dependency_overrides``."""

from typing import Annotated

from fastapi import Depends, Request

from app.core.config import Settings
from app.core.container import AppContainer


def get_container(request: Request) -> AppContainer:
    return request.app.state.container


ContainerDep = Annotated[AppContainer, Depends(get_container)]


def get_settings(container: ContainerDep) -> Settings:
    return container.settings


SettingsDep = Annotated[Settings, Depends(get_settings)]
