"""Registries so blocks, pipelines and apps can be looked up by name (CLI, GUI)."""
from __future__ import annotations

import importlib
import pkgutil
from typing import Callable

BLOCKS: dict[str, type] = {}
PIPELINES: dict[str, Callable] = {}
APPS: dict[str, type] = {}


def register_block(cls):
    BLOCKS[cls.__name__] = cls
    return cls


def register_pipeline(name: str):
    """Decorate ``def build(source: str | None) -> Pipeline``."""
    def deco(fn):
        PIPELINES[name] = fn
        return fn
    return deco


def register_app(name: str):
    """Decorate an ``App`` subclass; ``main.py --app name`` runs it."""
    def deco(cls):
        cls.app_name = name
        APPS[name] = cls
        return cls
    return deco


def discover(package: str = "pipelines") -> None:
    """Import every module of ``package`` so their decorators run."""
    pkg = importlib.import_module(package)
    for mod in pkgutil.iter_modules(pkg.__path__):
        importlib.import_module(f"{package}.{mod.name}")
