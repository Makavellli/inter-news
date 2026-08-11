"""实验模式: 在内存中覆盖配置参数(不改 YAML), 用于 A/B 权重对比。"""

from __future__ import annotations

from typing import Any

from club_news.config.models import ConfigBundle


def parse_override_spec(raw: str) -> dict[str, str]:
    """解析 "path.to.key=value,path2=value2" 形式的覆盖说明。"""
    spec: dict[str, str] = {}
    for part in raw.split(","):
        part = part.strip()
        if not part:
            continue
        if "=" not in part:
            raise ValueError(f"override 必须是 key=value 形式: {part!r}")
        key, value = part.split("=", 1)
        key = key.strip()
        if not key:
            raise ValueError("override key 不能为空")
        spec[key] = value.strip()
    return spec


def _coerce(value: str) -> Any:
    """字符串 -> 数值/布尔/原样。"""
    lowered = value.lower()
    if lowered in {"true", "false"}:
        return lowered == "true"
    try:
        return int(value)
    except ValueError:
        pass
    try:
        return float(value)
    except ValueError:
        return value


def apply_param_overrides(bundle: ConfigBundle, spec: dict[str, str]) -> ConfigBundle:
    """深拷贝配置并按点分路径覆盖参数; 覆盖后重新校验。"""
    variant = bundle.model_copy(deep=True)
    for path, raw in spec.items():
        parts = path.split(".")
        if len(parts) < 2:
            raise ValueError(f"override 路径过短: {path!r}")
        target: Any = variant
        for part in parts[:-1]:
            if isinstance(target, dict):
                if part not in target:
                    raise ValueError(f"未知配置路径: {path!r}")
                target = target[part]
            else:
                if not hasattr(target, part):
                    raise ValueError(f"未知配置路径: {path!r}")
                target = getattr(target, part)
        value = _coerce(raw)
        if isinstance(target, dict):
            if parts[-1] not in target:
                raise ValueError(f"未知配置路径: {path!r}")
            target[parts[-1]] = value
        else:
            if not hasattr(target, parts[-1]):
                raise ValueError(f"未知配置路径: {path!r}")
            setattr(target, parts[-1], value)
    # 重新校验, 保证覆盖后仍是合法配置
    return ConfigBundle.model_validate(variant.model_dump(mode="json"))
