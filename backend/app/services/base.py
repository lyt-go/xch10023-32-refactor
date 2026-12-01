"""模块服务基类：共享查询、登记、动作和统计骨架，业务差异留在各模块文件。

两处登记入口（类型资料登记 ``/api/intake/{module}`` 与旧资源入口 ``/api/{module}``）
都调用同一份接入登记决定 ``create_registration``，字段归属与受理边界只在此处判定：

* 未携带申请号时保持原有登记行为，输入输出与状态不变。
* 携带申请号时，首个成功登记的来源取得该申请的唯一登记号（初次接入）；
  同一申请号下另一来源域的资料按续办登记，不改写初次接入的来源映射与登记号。
"""
from __future__ import annotations

from typing import Any

from app.services.admission import Registration
from app.store import store

CLAIM_FIELD = "申请号"
NUMBER_FIELD = "登记编号"


class BaseModuleService:
    MODULE = ""
    ENTITY = ""
    OPERATION_TERM = ""
    LIST_FIELDS: list[str] = []
    REQUIRED_FIELDS: list[str] = []
    STATUS_ORDER: list[str] = []
    ACTION_RULES: dict[str, str] = {}
    NEGATIVE_ACTIONS: list[str] = []
    ACTION_HOLD = None
    # 参与申请号决定的来源身份字段；为空表示该模块不参与跨入口的接入决定。
    REGISTRATION_FIELDS: tuple[str, ...] = ()
    KEY_PREFIX = ""

    def list_entries(
        self,
        *,
        filters: dict[str, str] | None = None,
        keyword: str | None = None,
        status: str | None = None,
        page: int = 1,
        size: int = 20,
    ) -> tuple[list[dict[str, Any]], int]:
        rows = list(store.rows(self.MODULE))
        for field, expected in (filters or {}).items():
            if field in self.LIST_FIELDS:
                rows = [
                    row for row in rows
                    if expected.casefold() in str(row.get(field, "")).casefold()
                ]
        if keyword and self.LIST_FIELDS:
            field = self.LIST_FIELDS[0]
            rows = [row for row in rows if keyword.casefold() in str(row.get(field, "")).casefold()]
        if status:
            rows = [row for row in rows if row.get("status") == status]
        total = len(rows)
        start = (page - 1) * size
        return rows[start:start + size], total

    def get_entry(self, entry_id: int) -> dict[str, Any] | None:
        return store.find(self.MODULE, entry_id)

    # ---- 两处入口共用的接入登记决定 -------------------------------------

    @staticmethod
    def application_claim(values: dict[str, Any] | None) -> str:
        """仅显式的 ``申请号`` 触发接入登记决定，原有字段组合的行为保持不变。"""
        return str((values or {}).get(CLAIM_FIELD) or "").strip()

    def source_of(self, record: dict[str, Any] | None) -> str:
        if not record or not self.REGISTRATION_FIELDS:
            return ""
        return str(record.get(self.REGISTRATION_FIELDS[0]) or "").strip()

    def identity_for(self, record: dict[str, Any] | None) -> str:
        return self.source_of(record).casefold()

    def decision_records(self, claim: str | None) -> list[dict[str, Any]]:
        """同一申请号下的全部资料，按申请号关联而不改写登记编号。"""
        claim = (claim or "").strip()
        if not claim:
            return []
        return [
            row for row in store.rows(self.MODULE)
            if str(row.get(CLAIM_FIELD) or "").strip() == claim
            or str(row.get(NUMBER_FIELD) or "").strip() == claim
        ]

    def holder_for(self, claim: str | None) -> dict[str, Any] | None:
        """真正取得该申请唯一登记号的来源资料；仅限已形成接入决定的记录。"""
        return next(
            (row for row in self.decision_records(claim) if row.get("初次接入")),
            None,
        )

    def continuation_for(self, claim: str | None) -> dict[str, Any] | None:
        """最新一份更正资料；以最后登记者为值班人继续办理的对象。"""
        rows = [r for r in self.decision_records(claim) if r.get("替代来源")]
        return rows[-1] if rows else None

    def create_registration(
        self,
        values: dict[str, Any],
        claim: str | None = None,
        *,
        continue_claim: bool = True,
    ) -> Registration:
        """在单个写事务内完成登记决定；两处入口只消费同一个结论。"""
        with store.edit(self.MODULE):
            return self._create_entry(values, claim, continue_claim)

    def create_entry(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        """旧调用签名保持不变；携带申请号时同样形成同一份受理决定（不自动续办）。"""
        registration = self.create_registration(
            values, self.application_claim(values), continue_claim=False)
        return registration.entry, registration.missing

    def registration_message(self, registration: Registration) -> str:
        entity = self.ENTITY
        kind = registration.kind
        number = registration.number
        source = registration.source
        if kind == "缺字段":
            return f"缺少必填字段：{'、'.join(registration.missing)}"
        if kind == "重复登记":
            return (
                f"{entity}已登记：申请号 {registration.key} 已由来源域 {source} "
                f"取得登记编号 {number}，无需重复登记"
            )
        if kind == "重复续办":
            return (
                f"申请号 {registration.key} 的更正资料已登记为续办，来源域 {source} "
                f"仍保持登记编号 {number} 的初次接入；请核对后继续办理"
            )
        if kind == "冲突续办":
            return (
                f"申请号 {registration.key} 已由来源域 {source} 初次接入并取得登记编号 "
                f"{number}，更正资料已登记为续办；请核对后继续办理"
            )
        if kind == "冲突未受理":
            return (
                f"申请号 {registration.key} 已由来源域 {source} 初次接入并取得登记编号 "
                f"{number}，旧入口不能重复受理该资料；请在类型登记入口按续办提交"
            )
        return f"{entity}已登记"

    def admit_source(self, claim: str, domain: str) -> dict[str, Any]:
        """投递前核对接入资格：只承认取得该申请唯一登记编号的来源域。"""
        claim = (claim or "").strip()
        domain = (domain or "").strip()
        holder = self.holder_for(claim)
        shown = domain or "（未提供）"
        if holder is None:
            return {
                "ok": False,
                "message": f"申请号 {claim} 尚未形成初次接入决定，来源域 {shown} 不能送投递",
                "entry": None,
            }
        number = str(holder.get(NUMBER_FIELD) or "")
        admitted = self.source_of(holder)
        if domain and admitted.casefold() == domain.casefold():
            return {
                "ok": True,
                "message": (
                    f"来源域 {domain} 为申请号 {claim} 的初次接入，"
                    f"登记编号 {number}，承认接入资格"
                ),
                "entry": holder,
            }
        return {
            "ok": False,
            "message": (
                f"申请号 {claim} 的初次接入属于来源域 {admitted}（登记编号 {number}），"
                f"来源域 {shown} 未被承认，不能送投递"
            ),
            "entry": holder,
        }

    def decision_summary(self, claim: str) -> dict[str, Any]:
        """值班人回查：哪份资料取得初次接入，另一份如何继续办理。"""
        holder = self.holder_for(claim)
        continuation = self.continuation_for(claim)
        if holder is None:
            return {
                "ok": False,
                "message": f"申请号 {claim} 尚未形成初次接入决定" if claim else "缺少申请号",
                "holder": None,
                "continuation": None,
                "admitted_source": "",
            }
        number = str(holder.get(NUMBER_FIELD) or "")
        admitted = self.source_of(holder)
        if continuation is None:
            message = (
                f"申请号 {claim} 由来源域 {admitted} 初次接入，登记编号 {number}；"
                "尚未收到更正资料"
            )
        elif continuation.get("续办状态") == "已续办":
            message = (
                f"申请号 {claim} 由来源域 {admitted} 初次接入，登记编号 {number}；"
                f"更正来源域 {self.source_of(continuation)} 已完成续办"
            )
        else:
            message = (
                f"申请号 {claim} 由来源域 {admitted} 初次接入，登记编号 {number}；"
                f"更正来源域 {self.source_of(continuation)} 尚待续办"
            )
        return {
            "ok": True,
            "message": message,
            "holder": holder,
            "continuation": continuation,
            "admitted_source": admitted,
        }

    def action_guard(
        self, entry: dict[str, Any], action: str
    ) -> tuple[bool, str | None]:
        """动作前置核对：(是否拒绝, 说明)。默认放行。"""
        return False, None

    def after_action(self, entry: dict[str, Any], action: str) -> None:
        """动作生效后的续办追踪，默认不额外记录。"""

    # ---- 原有登记骨架 ---------------------------------------------------

    def _create_entry(
        self,
        values: dict[str, Any],
        claim: str | None = None,
        continue_claim: bool = True,
    ) -> Registration:
        missing = [
            field for field in self.REQUIRED_FIELDS
            if not str(values.get(field) or "").strip()
        ]
        if missing:
            return Registration(ok=False, missing=missing, kind="缺字段")
        rows = store.rows(self.MODULE)
        claim = (claim or "").strip() if self.REGISTRATION_FIELDS else ""
        if claim:
            return self._create_claimed(rows, values, claim, continue_claim)

        # 未携带申请号：保持原有登记行为。
        entry = {"id": max((int(row.get("id", 0)) for row in rows), default=0) + 1}
        entry.update({field: values.get(field) for field in self.LIST_FIELDS})
        entry["status"] = self.STATUS_ORDER[0]
        entry["pending"] = True
        entry["abnormal"] = False
        rows.append(entry)
        return Registration(entry=entry, kind="已登记")

    def _create_claimed(
        self,
        rows: list[dict[str, Any]],
        values: dict[str, Any],
        claim: str,
        continue_claim: bool,
    ) -> Registration:
        holder = self.holder_for(claim)
        identity = self.identity_for(values)
        if holder is not None:
            number = str(holder.get(NUMBER_FIELD) or "")
            source = self.source_of(holder)
            if self.identity_for(holder) == identity:
                return Registration(
                    entry=holder, kind="重复登记", key=claim, number=number, source=source)
            continuation = next(
                (row for row in self.decision_records(claim)
                 if row.get("替代来源") and self.identity_for(row) == identity), None)
            if continuation is not None:
                return Registration(
                    entry=continuation, kind="重复续办", key=claim,
                    number=number, source=source, admitted=holder)
            if not continue_claim:
                return Registration(
                    ok=False, entry=holder, kind="冲突未受理", key=claim,
                    number=number, source=source, admitted=holder)
            # 更正来源按续办登记：初次接入记录、登记编号与来源映射原样保留。
            entry = self._append_claimed(rows, values, claim, self._next_key(rows))
            entry["替代来源"] = {field: holder.get(field) for field in self.REGISTRATION_FIELDS}
            entry["续办状态"] = "待办理"
            return Registration(
                entry=entry, kind="冲突续办", key=claim,
                number=number, source=source, admitted=holder)

        # 初次接入：来源资料取得该申请的唯一内部登记编号（区别于申请号）。
        used = {str(row.get(NUMBER_FIELD) or "") for row in rows}
        number = self._next_key(rows) or claim
        while number in used:
            number = self._next_key(rows) or claim
            if number == claim:
                # 无内部编号前缀的模块以申请号自身作登记编号，同一申请号只会有一个初次接入。
                break
        entry = self._append_claimed(rows, values, claim, number)
        entry["初次接入"] = True
        return Registration(
            entry=entry, kind="已登记", key=claim, number=number,
            source=self.source_of(entry))

    def _append_claimed(
        self,
        rows: list[dict[str, Any]],
        values: dict[str, Any],
        claim: str,
        number: str,
    ) -> dict[str, Any]:
        entry: dict[str, Any] = {
            "id": max((int(row.get("id", 0)) for row in rows), default=0) + 1}
        entry.update({field: values.get(field) for field in self.LIST_FIELDS})
        entry[NUMBER_FIELD] = number
        entry[CLAIM_FIELD] = claim
        for field in self.REGISTRATION_FIELDS:
            entry[field] = values.get(field)
        entry["status"] = self.STATUS_ORDER[0]
        entry["pending"] = True
        entry["abnormal"] = False
        rows.append(entry)
        return entry

    def _next_key(self, rows: list[dict[str, Any]]) -> str | None:
        if not self.KEY_PREFIX:
            return None
        used = {str(row.get(NUMBER_FIELD) or "") for row in rows}
        numbers = []
        for key in used:
            if key.startswith(self.KEY_PREFIX + "-"):
                tail = key.split("-", 1)[1]
                if tail.isdigit():
                    numbers.append(int(tail))
        candidate = max(numbers, default=0) + 1
        while f"{self.KEY_PREFIX}-{candidate:04d}" in used:
            candidate += 1
        return f"{self.KEY_PREFIX}-{candidate:04d}"

    def run_action(self, entry_id: int, action: str) -> tuple[dict[str, Any] | None, str]:
        with store.edit(self.MODULE):
            return self._run_action(entry_id, action)

    def _run_action(self, entry_id: int, action: str) -> tuple[dict[str, Any] | None, str]:
        entry = store.find(self.MODULE, entry_id)
        if entry is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
        target = self.ACTION_RULES.get(action)
        if target is None:
            return None, f"动作「{action}」不属于{self.MODULE}可执行范围"
        refusal, note = self.action_guard(entry, action)
        if refusal:
            return entry, note
        hold = self.ACTION_HOLD
        if hold and action == hold['action']:
            field = hold['match_field']
            if not entry.get(field):
                return None, f"缺少{field}，无法核验"
            if any(row.get(field) == entry[field] and row['status'] == hold['source_status']
                   for row in store.rows(hold['source'])):
                return None, hold['message']
        entry["status"] = target
        entry["pending"] = target not in ("已确认", self.STATUS_ORDER[-1])
        entry["abnormal"] = action in self.NEGATIVE_ACTIONS
        self.after_action(entry, action)
        return entry, f"{self.ENTITY}已{action}"

    def domain_snapshot(self) -> dict[str, Any]:
        """返回本模块的状态统计与业务对象，供其他模块读取。"""
        rows = store.rows(self.MODULE)
        by_status = {
            status: sum(1 for row in rows if row.get("status") == status)
            for status in self.STATUS_ORDER
        }
        return {
            "module": self.MODULE,
            "entity": self.ENTITY,
            "artifact": f"{self.ENTITY}状态记录",
            "count": len(rows),
            "by_status": by_status,
            "abnormal": sum(1 for row in rows if row.get("abnormal")),
        }
