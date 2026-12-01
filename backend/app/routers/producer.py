"""发送方接入决定与投递资格：值班人回查、旧入口重试核对、投递前核验。"""
from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from app.services import service_for

router = APIRouter(prefix="/api/producer", tags=["发送方接入"])

MODULE = "producer"


class SourceAdmission(BaseModel):
    claim: str = Field(alias="申请号", min_length=1, pattern=r"\S")
    source: str = Field(alias="来源域", min_length=1, pattern=r"\S")


def producer_service():
    service = service_for(MODULE)
    if service is None:
        raise HTTPException(status_code=404, detail=f"未知业务模块：{MODULE}")
    return service


@router.get("/decision")
def decision(claim: str = Query(alias="申请号", min_length=1)) -> dict:
    """值班人回查：哪份来源资料取得初次接入，另一份如何继续办理。"""
    return producer_service().decision_summary(claim)


@router.post("/admission")
def admit(payload: SourceAdmission) -> dict:
    """按初次接入来源身份核验送投递资格；更正来源域不会被承认。"""
    return producer_service().admit_source(payload.claim, payload.source)
