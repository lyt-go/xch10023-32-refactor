"""发送方领域服务：字段、状态和动作来自业务配置，数据处理骨架由基类复用。

发送方同时承担类型资料登记（``/api/intake/producer``）与旧资源入口
（``/api/producer``）。两处入口共用基类的接入登记决定：``申请号`` 把两处资料串成
同笔申请，首个成功登记的来源域取得该申请的唯一登记编号（初次接入），更正来源域
按续办登记，不擦除已确认的来源映射。
"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService


class ProducerService(BaseModuleService):
    MODULE = "producer"
    ENTITY = "发送方"
    OPERATION_TERM = "确认接入"
    ACTION_HOLD = None
    REGISTRATION_FIELDS = ("来源域",)
    KEY_PREFIX = "PROD"
    LIST_FIELDS = ["发送端编号", "来源域", "接入时间", "登记编号", "负责人", "生效版本", "附注"]
    REQUIRED_FIELDS = ["发送端编号", "来源域", "接入时间"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"确认接入": "已确认", "提交确认": "待确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]

    def after_action(self, entry: dict[str, Any], action: str) -> None:
        """续办资料确认接入后标记为已续办；初次接入记录保持原有来源身份。"""
        if action == self.OPERATION_TERM and entry.get("替代来源"):
            entry["续办状态"] = "已续办"
