"""模块注册表：CLI 发现所有可用构建阶段。"""

from __future__ import annotations

from typing import Dict, Type

from .base import BuildModule

_REGISTRY: Dict[str, Type[BuildModule]] = {}


def register(name: str):
    def deco(cls: Type[BuildModule]) -> Type[BuildModule]:
        _REGISTRY[name] = cls
        return cls

    return deco


def get_module(name: str) -> Type[BuildModule]:
    if name not in _REGISTRY:
        raise KeyError(f"未知构建模块：{name}，可用：{list(_REGISTRY)}")
    return _REGISTRY[name]


def all_modules() -> Dict[str, Type[BuildModule]]:
    return dict(_REGISTRY)
