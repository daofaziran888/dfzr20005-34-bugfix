"""浓缩工序领域服务：承接过滤后的蜂蜜进行真空浓缩，上游过滤记录必须已确认。

浓缩只能引用「本次确认」且可交浓缩的过滤批次：过滤记录必须仍有有效的
采收关联、并且已经领到符合规格的原料桶。开工时把实际采收批次和获准领料
重量冻结到浓缩记录上，交接时按快照核对，不能凭已失效的错误关联开工。
"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.store import store


class ConcentrateService(BaseModuleService):
    MODULE = "concentrate"
    ENTITY = "浓缩记录"
    OPERATION_TERM = "记录浓缩"
    LIST_FIELDS = [
        "真空度设定", "浓缩温度", "蒸发水量", "终含水量", "关联过滤记录",
        "确认采收批次", "确认领料重量", "确认桶号",
        "登记编号", "负责人", "生效版本", "备注说明",
    ]
    REQUIRED_FIELDS = ["真空度设定", "浓缩温度", "蒸发水量", "关联过滤记录"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"记录浓缩": "已确认", "提交确认": "待确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]

    def _filter_ids(self, entry: dict[str, Any]) -> int | None:
        raw = entry.get("关联过滤记录")
        try:
            return int(raw)
        except (ValueError, TypeError):
            return None

    def validate_create(self, values: dict[str, Any]) -> tuple[bool, str]:
        filter_id = values.get("关联过滤记录")
        if filter_id is not None:
            try:
                fid = int(filter_id)
            except (ValueError, TypeError):
                return False, f"关联过滤记录 ID 无效：{filter_id}"
            if not store.exists("filter_station", fid):
                return False, f"关联过滤记录 {fid} 不存在或已被撤回"
        return True, ""

    def validate_action(self, entry: dict[str, Any], action: str) -> tuple[bool, str]:
        if action != "记录浓缩":
            return True, ""
        fid = self._filter_ids(entry)
        if fid is None:
            return False, f"关联过滤记录 ID 无效：{entry.get('关联过滤记录')}"
        if not store.exists_confirmed("filter_station", fid):
            return False, f"关联过滤记录 {fid} 未确认，请先确认过滤记录后再浓缩"

        filter_entry = store.find("filter_station", fid) or {}
        extract_id, error = self._extract_id(store, filter_entry)
        if extract_id is None:
            return False, (
                f"关联过滤记录 {fid} 的采收关联已失效（{error}），"
                f"不能凭原关联开工，请先补办过滤记录"
            )
        if not store.exists_confirmed("honey_extract", extract_id):
            return False, (
                f"关联过滤记录 {fid} 对应的采收批次 {extract_id} 已失效，"
                f"不能凭原关联开工，请先补办过滤记录"
            )
        if store.claim_of_filter(fid) is None:
            return False, (
                f"关联过滤记录 {fid} 尚未领到符合规格的原料桶，"
                f"不能开工，请先补办过滤记录"
            )
        return True, ""

    @staticmethod
    def _extract_id(store_ref, filter_entry: dict[str, Any]) -> tuple[int | None, str]:
        raw = filter_entry.get("关联采收批次")
        try:
            eid = int(raw)
        except (ValueError, TypeError):
            return None, f"关联采收批次 ID 无效：{raw}"
        extract = store_ref.find("honey_extract", eid)
        if extract is None:
            return None, f"采收批次 {eid} 不存在"
        if extract.get("status") != "已确认":
            return None, f"采收批次 {eid} 当前为{extract.get('status')}"
        return eid, ""

    def run_action(
        self,
        entry_id: int,
        action: str,
        values: dict[str, Any] | None = None,
    ) -> tuple[dict[str, Any] | None, str]:
        entry = store.find(self.MODULE, entry_id)
        if entry is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
        if action != "记录浓缩":
            return super().run_action(entry_id, action, values)

        ok, msg = self.validate_action(entry, action)
        if not ok:
            return None, msg

        fid = self._filter_ids(entry)
        assert fid is not None
        claim = store.claim_of_filter(fid) or {}
        entry["确认采收批次"] = claim.get("关联采收批次")
        entry["确认领料重量"] = claim.get("重量")
        entry["确认桶号"] = claim.get("桶号")
        return self.apply_status(entry, action)

    def derived_fields(self, entry: dict[str, Any]) -> dict[str, Any]:
        fid = self._filter_ids(entry)
        filter_entry = store.find("filter_station", fid) if fid is not None else None
        confirmed = entry.get("status") == "已确认"

        if fid is None or filter_entry is None:
            return {
                "过滤来源": "关联过滤记录不存在",
                "可开工": "否",
                "实际采收批次": "—",
                "获准领料重量": "—",
                "领料桶号": "—",
                "交接说明": "关联过滤记录无效，请重新选择",
            }

        extract_id, error = self._extract_id(store, filter_entry)
        claim = store.claim_of_filter(fid)
        if filter_entry.get("status") != "已确认":
            ready, note = False, f"过滤记录 {fid} 当前为{filter_entry.get('status')}，未确认"
        elif extract_id is None:
            ready, note = False, f"过滤记录的采收关联失效：{error}"
        elif claim is None:
            ready, note = False, f"过滤记录 {fid} 未领到符合规格的原料桶"
        else:
            ready, note = True, "可开工"

        if confirmed and entry.get("确认采收批次") is not None:
            actual = entry.get("确认采收批次")
            weight = entry.get("确认领料重量")
            bucket = entry.get("确认桶号")
            source = "本次确认快照"
        elif ready and claim:
            actual = claim.get("关联采收批次")
            weight = claim.get("重量")
            bucket = claim.get("桶号")
            source = "过滤记录领料结果"
        else:
            # 上游关联失效或未领料时不展示可被误用的“实际采收/重量”。
            actual = weight = bucket = "—"
            source = "无有效来源"

        return {
            "过滤来源": f"过滤记录 {fid}",
            "可开工": "可开工" if ready else "不可开工",
            "实际采收批次": actual if actual is not None else "—",
            "获准领料重量": weight if weight is not None else "—",
            "领料桶号": bucket if bucket is not None else "—",
            "交接说明": note,
            "数据来源": source,
        }
