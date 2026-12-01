"""接入登记决定：两处入口共用同一份受理结果，避免各自维护字段归属。"""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class Registration:
    """一次登记尝试的结论，旧资源入口与类型登记入口都据此渲染各自反馈。"""

    ok: bool = True
    entry: dict | None = None
    admitted: dict | None = None
    missing: list[str] = field(default_factory=list)
    # 缺字段 | 已登记 | 重复登记 | 冲突续办 | 重复续办 | 冲突未受理
    kind: str = "已登记"
    key: str = ""       # 申请号
    number: str = ""    # 初次接入记录的内部登记编号
    source: str = ""    # 初次接入来源域
