"""业务路由汇总：所有模块共用一套资源路由，由领域服务完成分派。

发送方的接入决定路由必须排在通用 ``/api/{module}`` 之前注册，避免
``/api/producer/decision`` 被动态路径抢先匹配。
"""
from __future__ import annotations

from app.routers import producer, resource

ROUTERS = [producer, resource]
