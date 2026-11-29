"""内存数据仓库：给每个业务模块准备一份可筛选、可流转的示例数据。

真实项目里这里会换成数据库访问层；当前实现只依赖标准库，保证克隆下来就能起。
"""
from __future__ import annotations

from typing import Any

from app.seed import SEED_ROWS


class Store:
    def __init__(self) -> None:
        self._tables: dict[str, list[dict[str, Any]]] = {
            name: [dict(row) for row in rows] for name, rows in SEED_ROWS.items()
        }

    def module_names(self) -> list[str]:
        return sorted(self._tables)

    def rows(self, module: str) -> list[dict[str, Any]]:
        return self._tables.setdefault(module, [])

    def find(self, module: str, entry_id: int) -> dict[str, Any] | None:
        for row in self.rows(module):
            if int(row.get("id", 0)) == entry_id:
                return row
        return None

    def find_by_field(self, module: str, field: str, value: Any) -> list[dict[str, Any]]:
        """查找指定模块中字段匹配的所有记录。"""
        results = []
        for row in self.rows(module):
            if str(row.get(field, "")) == str(value):
                results.append(row)
        return results

    def exists(self, module: str, entry_id: int) -> bool:
        """检查记录是否存在且未被撤回。"""
        entry = self.find(module, entry_id)
        return entry is not None and entry.get("status") != "已撤回"

    def exists_confirmed(self, module: str, entry_id: int) -> bool:
        """检查记录是否存在且已确认。"""
        entry = self.find(module, entry_id)
        return entry is not None and entry.get("status") == "已确认"

    def get_confirmed_ids(self, module: str) -> set[int]:
        """获取模块中所有已确认记录的ID集合。"""
        return {
            int(row["id"]) for row in self.rows(module)
            if row.get("status") == "已确认"
        }

    def get_active_treatments(self, module: str, colony_id: int) -> list[dict[str, Any]]:
        """获取指定蜂群的有效病害防治记录（休药期内）。"""
        from datetime import date, datetime
        today = date.today()
        active = []
        for row in self.rows(module):
            if row.get("status") != "已确认":
                continue
            linked_colony = row.get("关联蜂群")
            if linked_colony is not None and int(linked_colony) != colony_id:
                continue
            withdrawal_str = row.get("休药期限")
            if withdrawal_str:
                try:
                    withdrawal_date = datetime.strptime(withdrawal_str, "%Y-%m-%d").date()
                    if withdrawal_date >= today:
                        active.append(row)
                except (ValueError, TypeError):
                    pass
        return active

    # ========== 采收原料桶与领料占用 ==========
    # 采收批次的原料按“桶”管理，同一只桶同一时刻只能被一张过滤工单领用。
    # 过滤记录用「领用桶号」「领料重量」记录领料结果；撤回即释放占用。

    def raw_buckets(self, extract_id: int) -> list[dict[str, Any]]:
        """返回采收批次的原料桶清单；没有桶明细时按蜜脾数量折算一只虚拟桶。"""
        entry = self.find("honey_extract", extract_id)
        if entry is None:
            return []
        buckets = entry.get("原料桶")
        if isinstance(buckets, list) and buckets:
            return [dict(bucket) for bucket in buckets]
        try:
            weight = float(str(entry.get("蜜脾数量", 0)).strip() or 0)
        except (TypeError, ValueError):
            weight = 0.0
        return [{"桶号": f"E{extract_id}-01", "重量": weight, "符合规格": True}]

    def bucket_claims(self) -> dict[str, dict[str, Any]]:
        """桶号 → 占用该桶的过滤记录（只认确认时冻结的领料结果）。"""
        claims: dict[str, dict[str, Any]] = {}
        for row in self.rows("filter_station"):
            if row.get("status") == "已撤回":
                continue
            bucket_no = row.get("确认桶号")
            if bucket_no:
                claims[str(bucket_no)] = row
        return claims

    def claim_of_filter(self, filter_id: int) -> dict[str, Any] | None:
        """返回过滤记录确认时冻结的领料结果；未确认或已撤回时返回 None。"""
        row = self.find("filter_station", filter_id)
        if row is None or row.get("status") == "已撤回":
            return None
        bucket_no = row.get("确认桶号")
        if not bucket_no:
            return None
        return {
            "桶号": str(bucket_no),
            "重量": row.get("确认领料重量"),
            "关联采收批次": row.get("确认采收批次"),
        }

    def extraction_availability(self, extract_id: int) -> dict[str, Any]:
        """汇总采收批次的原料可用情况，供过滤登记选用与提示。"""
        entry = self.find("honey_extract", extract_id)
        if entry is None:
            return {"可用": False, "原因": f"采收批次 {extract_id} 不存在", "可用桶": []}
        if entry.get("status") == "已撤回":
            return {"可用": False, "原因": f"采收批次 {extract_id} 已撤回", "可用桶": []}
        if entry.get("status") != "已确认":
            return {
                "可用": False,
                "原因": f"采收批次 {extract_id} 尚未确认",
                "可用桶": [],
            }
        claims = self.bucket_claims()
        conforming = [b for b in self.raw_buckets(extract_id) if b.get("符合规格") is not False]
        free = [b for b in conforming if str(b.get("桶号")) not in claims]
        if not conforming:
            reason = f"采收批次 {extract_id} 没有符合规格的原料桶"
        elif not free:
            holders = sorted({
                str(claims[str(b.get("桶号"))].get("id"))
                for b in conforming if str(b.get("桶号")) in claims
            })
            reason = (
                f"采收批次 {extract_id} 符合规格的原料桶已被过滤工单"
                f" {'、'.join(holders)} 领用"
            )
        else:
            reason = ""
        return {
            "可用": bool(free),
            "原因": reason,
            "可用桶": free,
            "符合规格桶数": len(conforming),
        }

    def overview(self) -> dict[str, object]:
        modules: list[dict[str, object]] = []
        for name in self.module_names():
            rows = self.rows(name)
            modules.append({
                "name": name,
                "created": len(rows),
                "pending": sum(1 for row in rows if row.get("pending")),
                "abnormal": sum(1 for row in rows if row.get("abnormal")),
            })
        cards = [
            {"label": "业务模块", "value": len(modules)},
            {"label": "今日新增", "value": sum(int(item["created"]) for item in modules)},
            {"label": "待处理", "value": sum(int(item["pending"]) for item in modules)},
            {"label": "异常量", "value": sum(int(item["abnormal"]) for item in modules)},
        ]
        return {"cards": cards, "modules": modules}


store = Store()