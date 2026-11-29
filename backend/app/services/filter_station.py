"""过滤工段领域服务：承接采收批次，执行过滤处理，上游采收批次必须已确认。

过滤记录是采收原料进入浓缩工序的唯一入口：
- 登记时必须显式填写「关联采收批次」，页面不再漏项；
- 确认时必须从该采收批次符合规格、且未被其他工单领用的原料桶中领料；
- 领料结果（桶号、重量）随记录冻结，一张工单最多领到同一只桶；
- 关联采收被撤回或改选时，本行不会静默改挂其他批次，必须由操作者显式
  执行「重新关联」，原有滤网目数、温度等登记参数原样保留，便于重新办理。
"""
from __future__ import annotations

import threading
from typing import Any

from app.services.base import BaseModuleService
from app.store import store

# 同一时刻只允许一个确认动作完成“校验 + 领料”，避免两张工单同时抢到同一只桶。
_CLAIM_LOCK = threading.Lock()


class FilterStationService(BaseModuleService):
    MODULE = "filter_station"
    ENTITY = "过滤记录"
    OPERATION_TERM = "记录过滤"
    LIST_FIELDS = [
        "滤网目数", "过滤温度", "过滤时长", "杂质含量", "关联采收批次",
        "关联变更记录",
        "登记编号", "负责人", "生效版本", "备注说明",
    ]
    # 领料结果只由确认动作写入，登记表单不能自带。
    INTERNAL_FIELDS = [
        "领用桶号", "领料重量",
        "确认采收批次", "确认领料重量", "确认桶号",
    ]
    REQUIRED_FIELDS = ["滤网目数", "过滤温度", "过滤时长", "关联采收批次"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {
        "记录过滤": "已确认",
        "提交确认": "待确认",
        "重新关联": "草稿",
        "撤回记录": "已撤回",
    }
    NEGATIVE_ACTIONS = ["撤回记录"]

    # ---------- 关联校验 ----------

    def _linked_extract(self, entry: dict[str, Any]) -> tuple[int | None, str]:
        raw = entry.get("关联采收批次")
        if raw is None or str(raw).strip() == "":
            return None, "未填写关联采收批次"
        try:
            return int(raw), ""
        except (ValueError, TypeError):
            return None, f"关联采收批次 ID 无效：{raw}"

    def _link_state(self, entry: dict[str, Any]) -> tuple[bool, str, dict[str, Any] | None]:
        eid, error = self._linked_extract(entry)
        if eid is None:
            return False, error, None
        extract = store.find("honey_extract", eid)
        if extract is None:
            return False, f"关联采收批次 {eid} 不存在", None
        if extract.get("status") == "已撤回":
            return (
                False,
                f"关联采收批次 {eid} 已撤回，本行不会自动改挂其他批次，"
                f"请重新选择有效采收批次后重新办理",
                extract,
            )
        if extract.get("status") != "已确认":
            return (
                False,
                f"关联采收批次 {eid} 未确认，请先确认采收批次后再过滤",
                extract,
            )
        return True, "", extract

    # ---------- 登记 ----------

    def validate_create(self, values: dict[str, Any]) -> tuple[bool, str]:
        raw = values.get("关联采收批次")
        if raw is None or str(raw).strip() == "":
            # REQUIRED_FIELDS 已给出“缺少必填字段”的提示，这里兜底保证不漏项。
            return False, "缺少必填字段：关联采收批次"
        try:
            eid = int(raw)
        except (ValueError, TypeError):
            return False, f"关联采收批次 ID 无效：{raw}"
        if not store.exists("honey_extract", eid):
            return False, f"关联采收批次 {eid} 不存在或已被撤回"
        return True, ""

    # ---------- 动作 ----------

    def validate_action(self, entry: dict[str, Any], action: str) -> tuple[bool, str]:
        if action == "记录过滤":
            valid, reason, _ = self._link_state(entry)
            if not valid:
                return False, reason
            available = store.extraction_availability(int(entry["关联采收批次"]))
            if not available["可用"]:
                return False, (
                    f"{available['原因']}，请改选有效的采收批次或等待原料释放，"
                    f"登记参数已保留，可重新办理"
                )
            return True, ""
        if action == "重新关联":
            if entry.get("status") in ("已确认", "已撤回"):
                return False, (
                    f"过滤记录 {entry.get('id')} 当前为{entry.get('status')}，"
                    f"不能改挂采收批次；请登记新的过滤记录"
                )
            return True, ""
        return True, ""

    def run_action(
        self,
        entry_id: int,
        action: str,
        values: dict[str, Any] | None = None,
    ) -> tuple[dict[str, Any] | None, str]:
        if action == "重新关联":
            return self._rebind(entry_id, values or {})

        entry = store.find(self.MODULE, entry_id)
        if entry is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
        if self.ACTION_RULES.get(action) != "已确认":
            return super().run_action(entry_id, action, values)

        # 确认过滤：校验与领料必须原子完成，同一只桶只能被一张工单领走。
        with _CLAIM_LOCK:
            ok, msg = self.validate_action(entry, action)
            if not ok:
                return None, msg
            eid, _ = self._linked_extract(entry)
            assert eid is not None
            availability = store.extraction_availability(eid)
            bucket_no = entry.get("领用桶号")
            free = [
                bucket for bucket in availability["可用桶"]
                if not bucket_no or str(bucket.get("桶号")) == str(bucket_no)
            ]
            if not free:
                return None, (
                    f"{availability['原因']}，请改选有效的采收批次或等待原料释放，"
                    f"登记参数已保留，可重新办理"
                )
            bucket = free[0]
            entry["关联采收批次"] = eid
            entry["领用桶号"] = str(bucket.get("桶号"))
            entry["领料重量"] = bucket.get("重量")
            entry["确认采收批次"] = eid
            entry["确认领料重量"] = bucket.get("重量")
            entry["确认桶号"] = str(bucket.get("桶号"))
            return self.apply_status(entry, action)

    def _rebind(self, entry_id: int, values: dict[str, Any]) -> tuple[dict[str, Any] | None, str]:
        entry = store.find(self.MODULE, entry_id)
        if entry is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
        ok, msg = self.validate_action(entry, "重新关联")
        if not ok:
            return None, msg

        raw = values.get("关联采收批次")
        if raw is None or str(raw).strip() == "":
            return None, "重新关联必须由操作者明确选择新的有效采收批次"
        try:
            new_id = int(raw)
        except (ValueError, TypeError):
            return None, f"关联采收批次 ID 无效：{raw}"
        if not store.exists_confirmed("honey_extract", new_id):
            return None, f"关联采收批次 {new_id} 不存在、未确认或已被撤回，不能作为替换批次"

        old_id = entry.get("关联采收批次")
        if str(old_id) == str(new_id):
            return None, f"关联采收批次已经是 {new_id}，无需重复替换"

        history = list(entry.get("关联变更记录") or [])
        history.append({"原关联采收": old_id, "新关联采收": new_id, "操作": "操作者确认替换"})
        # 显式替换：只改关联与领料结果，滤网目数、温度等登记参数原样保留。
        entry["关联采收批次"] = new_id
        entry["关联变更记录"] = history
        entry["领用桶号"] = None
        entry["领料重量"] = None
        entry["确认采收批次"] = None
        entry["确认领料重量"] = None
        entry["确认桶号"] = None
        return self.apply_status(entry, "重新关联")

    # ---------- 展示 ----------

    def derived_fields(self, entry: dict[str, Any]) -> dict[str, Any]:
        valid, reason, extract = self._link_state(entry)
        confirmed = entry.get("status") == "已确认"
        claim = store.claim_of_filter(int(entry["id"]))

        if entry.get("status") == "已撤回":
            handover = "已撤回"
            handover_reason = "过滤记录已撤回，不能交浓缩"
        elif confirmed and valid and claim:
            handover = "可交浓缩"
            handover_reason = ""
        elif confirmed:
            handover = "需补办"
            handover_reason = reason or ("" if claim else "尚未领用符合规格的原料桶")
        else:
            handover = "需补办"
            handover_reason = f"过滤记录当前为{entry.get('status')}，尚未确认"

        if confirmed and entry.get("确认采收批次") is not None:
            actual = entry.get("确认采收批次")
        elif valid:
            actual = int(entry["关联采收批次"])
        else:
            actual = None

        return {
            "关联采收有效性": (
                f"有效：采收批次 {extract.get('id')} 已确认" if valid and extract else f"失效：{reason}"
            ),
            "实际采收批次": actual if actual is not None else "—",
            "获准领料重量": entry.get("确认领料重量") if claim else "—",
            "领料桶号": entry.get("确认桶号") if claim else "—",
            "可否交浓缩": handover,
            "需补办原因": handover_reason,
        }
