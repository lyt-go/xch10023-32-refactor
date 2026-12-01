"""Typed intake endpoints used by dispatch clients; OpenAPI includes each module's fields.

本入口与旧资源入口共享服务层的接入登记决定；缺字段反馈保持 422 + ``detail.missing``。
"""
from fastapi import APIRouter, HTTPException
from app.intake_fields import PAYLOADS
from app.schemas import ActionResult
from app.services import service_for

router = APIRouter(prefix="/api/intake", tags=["资料登记"])


def register(module, model):
    service = service_for(module)

    def register_entry(payload: model):
        values = payload.model_dump(by_alias=True, exclude_none=True)
        registration = service.create_registration(
            values, service.application_claim(values), continue_claim=True)
        if registration.missing:
            raise HTTPException(422, detail={"missing": registration.missing})
        return ActionResult(
            ok=registration.ok,
            message=service.registration_message(registration),
            entry=registration.entry,
        )

    router.add_api_route(
        "/" + module,
        register_entry,
        methods=["POST"],
        status_code=201,
        response_model=ActionResult,
        name=f"intake_{module}",
        summary=f"登记{service.ENTITY}",
    )


for module_key, payload_model in PAYLOADS.items():
    register(module_key, payload_model)
