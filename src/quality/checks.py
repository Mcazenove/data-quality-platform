"""质量检查具体实现 - 各类型规则的SQL生成与结果判定"""
import json
from datetime import date, timedelta
from typing import Dict, Optional, Tuple
from src.utils.logger import setup_logger


class QualityChecks:
    """质量检查SQL生成器与结果判定器"""

    def __init__(self, config: dict):
        self.config = config
        self.logger = setup_logger("quality_checks", config)

    def build_check_sql(self, rule: dict) -> Optional[str]:
        """根据规则类型生成检查SQL"""
        rule_type = rule["rule_type"]
        params = json.loads(rule["rule_params"]) if isinstance(rule["rule_params"], str) else rule["rule_params"]
        db = rule["target_db"]
        table = rule["target_table"]
        full_table = f"{db}.{table}"

        if rule_type == "null_rate":
            return self._build_null_rate_sql(full_table, params)
        elif rule_type == "pk_dup":
            return self._build_pk_dup_sql(full_table, params)
        elif rule_type == "volume_fluctuation":
            return self._build_volume_sql(full_table)
        elif rule_type == "partition_timeliness":
            return self._build_partition_timeliness_sql(full_table, params)
        elif rule_type == "custom_sql":
            return params.get("sql", None)
        else:
            self.logger.warning(f"未知规则类型: {rule_type}")
            return None

    def evaluate_result(self, rule: dict, query_result: list) -> Dict:
        """根据查询结果评估是否通过"""
        rule_type = rule["rule_type"]
        params = json.loads(rule["rule_params"]) if isinstance(rule["rule_params"], str) else rule["rule_params"]
        today = date.today().isoformat()

        base = {
            "rule_id": rule["id"],
            "rule_name": rule["rule_name"],
            "rule_type": rule_type,
            "target_db": rule["target_db"],
            "target_table": rule["target_table"],
            "target_column": rule.get("target_column"),
            "severity": rule["severity"],
            "check_date": today
        }

        if not query_result:
            base.update({
                "check_value": None,
                "threshold_value": None,
                "is_passed": 0,
                "detail_msg": "查询无结果, 可能表不存在或为空"
            })
            return base

        row = query_result[0]

        if rule_type == "null_rate":
            return self._eval_null_rate(base, row, params)
        elif rule_type == "pk_dup":
            return self._eval_pk_dup(base, row, params)
        elif rule_type == "volume_fluctuation":
            return self._eval_volume(base, row, params)
        elif rule_type == "partition_timeliness":
            return self._eval_partition_timeliness(base, row, params)
        elif rule_type == "custom_sql":
            return self._eval_custom_sql(base, row, params)
        else:
            base.update({"check_value": None, "threshold_value": None, "is_passed": 0,
                         "detail_msg": f"未知规则类型: {rule_type}"})
            return base

    # ============== SQL生成 ==============

    def _build_null_rate_sql(self, table: str, params: dict) -> str:
        col = params["column"]
        return f"""
            SELECT
                COUNT(*) AS total_cnt,
                SUM(CASE WHEN {col} IS NULL OR TRIM(CAST({col} AS STRING)) = '' THEN 1 ELSE 0 END) AS null_cnt,
                ROUND(SUM(CASE WHEN {col} IS NULL OR TRIM(CAST({col} AS STRING)) = '' THEN 1 ELSE 0 END)
                      / COUNT(*), 4) AS null_rate
            FROM {table}
        """

    def _build_pk_dup_sql(self, table: str, params: dict) -> str:
        col = params["column"]
        return f"""
            SELECT
                COUNT(*) AS total_cnt,
                COUNT(DISTINCT {col}) AS distinct_cnt,
                COUNT(*) - COUNT(DISTINCT {col}) AS dup_cnt
            FROM {table}
        """

    def _build_volume_sql(self, table: str) -> str:
        return f"SELECT COUNT(*) AS row_count FROM {table}"

    def _build_partition_timeliness_sql(self, table: str, params: dict) -> str:
        part_col = params.get("partition_col", "dt")
        return f"""
            SELECT
                MAX({part_col}) AS latest_partition,
                CURRENT_TIMESTAMP() AS check_time
            FROM {table}
        """

    # ============== 结果评估 ==============

    def _eval_null_rate(self, base: dict, row: dict, params: dict) -> dict:
        threshold = params.get("threshold", 0.05)
        # row keys可能有大小写差异
        null_rate = float(row.get("null_rate", row.get("NULL_RATE", 0)) or 0)
        total = int(row.get("total_cnt", row.get("TOTAL_CNT", 0)) or 0)
        null_cnt = int(row.get("null_cnt", row.get("NULL_CNT", 0)) or 0)

        is_passed = 1 if null_rate <= threshold else 0
        base.update({
            "check_value": null_rate,
            "threshold_value": threshold,
            "is_passed": is_passed,
            "detail_msg": f"空值率={null_rate:.4f} (阈值={threshold}), "
                         f"总行数={total}, 空值数={null_cnt}"
        })
        return base

    def _eval_pk_dup(self, base: dict, row: dict, params: dict) -> dict:
        total = int(row.get("total_cnt", row.get("TOTAL_CNT", 0)) or 0)
        distinct = int(row.get("distinct_cnt", row.get("DISTINCT_CNT", 0)) or 0)
        dup_cnt = total - distinct

        is_passed = 1 if dup_cnt == 0 else 0
        base.update({
            "check_value": dup_cnt,
            "threshold_value": 0,
            "is_passed": is_passed,
            "detail_msg": f"重复数={dup_cnt} (总数={total}, 去重={distinct})"
        })
        return base

    def _eval_volume(self, base: dict, row: dict, params: dict) -> dict:
        """数据量波动检查 - 需要历史数据对比(简化版: 仅检查是否有数据)"""
        row_count = int(row.get("row_count", row.get("ROW_COUNT", 0)) or 0)
        threshold = params.get("fluctuation_threshold", 0.3)

        # 简化实现: 检查表是否为空
        is_passed = 1 if row_count > 0 else 0
        base.update({
            "check_value": row_count,
            "threshold_value": threshold,
            "is_passed": is_passed,
            "detail_msg": f"当前数据量={row_count}, 波动阈值={threshold}"
        })
        return base

    def _eval_partition_timeliness(self, base: dict, row: dict, params: dict) -> dict:
        """分区时效性检查"""
        latest = row.get("latest_partition", row.get("LATEST_PARTITION", None))
        expected_hours = params.get("expected_delay_hours", 4)

        if latest is None:
            base.update({
                "check_value": None, "threshold_value": expected_hours,
                "is_passed": 0, "detail_msg": "无分区数据"
            })
        else:
            today = date.today().isoformat()
            yesterday = (date.today() - timedelta(days=1)).isoformat()
            # 简化判断: 最新分区是否 >= 昨天
            is_passed = 1 if str(latest) >= yesterday else 0
            base.update({
                "check_value": None,
                "threshold_value": expected_hours,
                "is_passed": is_passed,
                "detail_msg": f"最新分区={latest}, 预期最大延迟={expected_hours}h"
            })
        return base

    def _eval_custom_sql(self, base: dict, row: dict, params: dict) -> dict:
        """自定义SQL检查"""
        operator = params.get("operator", "eq")
        expected = params.get("expected", 0)
        # 取第一个字段的值
        actual = list(row.values())[0] if row else None

        if actual is not None:
            actual = float(actual)
            if operator == "eq":
                is_passed = 1 if actual == expected else 0
            elif operator == "lt":
                is_passed = 1 if actual < expected else 0
            elif operator == "gt":
                is_passed = 1 if actual > expected else 0
            elif operator == "lte":
                is_passed = 1 if actual <= expected else 0
            elif operator == "gte":
                is_passed = 1 if actual >= expected else 0
            else:
                is_passed = 0
        else:
            is_passed = 0

        base.update({
            "check_value": actual,
            "threshold_value": expected,
            "is_passed": is_passed,
            "detail_msg": f"实际值={actual}, 预期: {operator} {expected}"
        })
        return base
