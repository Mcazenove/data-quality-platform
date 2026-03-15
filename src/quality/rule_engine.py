"""质量规则引擎 - 编排质量检查的执行流程"""
import json
from datetime import date
from typing import List, Dict, Optional
from src.metadata.mysql_client import MetaDBClient
from src.quality.checks import QualityChecks
from src.quality.alerter import Alerter
from src.utils.logger import setup_logger


class RuleEngine:
    """质量规则引擎

    执行流程:
    1. 从MySQL加载启用的质量规则
    2. 对每条规则生成检查SQL
    3. 通过Hive/MySQL执行检查SQL
    4. 评估结果并写入检查记录
    5. 对不通过的规则触发告警
    6. 计算各表的质量评分
    """

    def __init__(self, config: dict):
        self.config = config
        self.db = MetaDBClient(config)
        self.checks = QualityChecks(config)
        self.alerter = Alerter(config)
        self.logger = setup_logger("rule_engine", config)
        self._hive_conn = None

    def _get_query_executor(self):
        """获取查询执行器(Hive或MySQL)"""
        engine = self.config.get("quality", {}).get("engine", "hive")

        if engine == "hive":
            return self._execute_hive_query
        else:
            return self._execute_mysql_query

    def _execute_hive_query(self, sql: str) -> List[Dict]:
        """通过PyHive执行Hive查询"""
        try:
            from pyhive import hive
            hive_cfg = self.config["hive"]
            conn = hive.connect(
                host=hive_cfg["host"],
                port=hive_cfg["port"],
                username=hive_cfg.get("user", "hive"),
                database=hive_cfg.get("database", "default"),
                auth=hive_cfg.get("auth", "NOSASL")
            )
            cursor = conn.cursor()
            cursor.execute(sql)
            columns = [desc[0] for desc in cursor.description] if cursor.description else []
            rows = cursor.fetchall()
            cursor.close()
            conn.close()
            return [dict(zip(columns, row)) for row in rows]
        except Exception as e:
            self.logger.error(f"Hive查询失败: {e}\nSQL: {sql[:200]}")
            return []

    def _execute_mysql_query(self, sql: str) -> List[Dict]:
        """通过MySQL执行查询(本地测试用)"""
        try:
            with self.db.get_conn() as conn:
                with conn.cursor() as cur:
                    cur.execute(sql)
                    return cur.fetchall()
        except Exception as e:
            self.logger.error(f"MySQL查询失败: {e}\nSQL: {sql[:200]}")
            return []

    def run_all_checks(self, target_db: str = None) -> Dict:
        """执行所有启用的质量检查"""
        self.logger.info("=" * 60)
        self.logger.info("开始执行质量检查...")
        self.logger.info("=" * 60)

        rules = self.db.get_enabled_rules(target_db)
        self.logger.info(f"加载到 {len(rules)} 条启用规则")

        execute = self._get_query_executor()
        results = []
        passed_count = 0
        failed_count = 0

        for rule in rules:
            self.logger.info(f"  执行规则: [{rule['severity']}] {rule['rule_name']}")

            # 生成检查SQL
            check_sql = self.checks.build_check_sql(rule)
            if not check_sql:
                self.logger.warning(f"    无法生成检查SQL, 跳过")
                continue

            # 执行查询
            query_result = execute(check_sql.strip())

            # 评估结果
            eval_result = self.checks.evaluate_result(rule, query_result)
            results.append(eval_result)

            if eval_result["is_passed"]:
                passed_count += 1
                self.logger.info(f"    ✓ 通过 - {eval_result['detail_msg']}")
            else:
                failed_count += 1
                self.logger.warning(f"    ✗ 不通过 - {eval_result['detail_msg']}")
                # 触发告警
                self.alerter.send_alert(rule, eval_result)

        # 批量写入检查结果
        self.db.batch_insert_check_results(results)

        # 计算表级质量评分
        self._calculate_table_scores(results)

        summary = {
            "total_rules": len(rules),
            "executed": len(results),
            "passed": passed_count,
            "failed": failed_count,
            "pass_rate": f"{passed_count / len(results) * 100:.1f}%" if results else "N/A",
            "check_date": date.today().isoformat()
        }

        self.logger.info("=" * 60)
        self.logger.info(f"质量检查完成: 总计={summary['total_rules']}, "
                        f"通过={passed_count}, 失败={failed_count}, "
                        f"通过率={summary['pass_rate']}")
        self.logger.info("=" * 60)

        return summary

    def run_single_check(self, rule_id: int) -> Optional[Dict]:
        """执行单条规则检查"""
        rules = self.db.get_enabled_rules()
        target_rule = None
        for r in rules:
            if r["id"] == rule_id:
                target_rule = r
                break

        if not target_rule:
            self.logger.error(f"规则ID={rule_id}不存在或未启用")
            return None

        execute = self._get_query_executor()
        check_sql = self.checks.build_check_sql(target_rule)
        if not check_sql:
            return None

        query_result = execute(check_sql.strip())
        eval_result = self.checks.evaluate_result(target_rule, query_result)
        self.db.batch_insert_check_results([eval_result])

        if not eval_result["is_passed"]:
            self.alerter.send_alert(target_rule, eval_result)

        return eval_result

    def _calculate_table_scores(self, results: List[Dict]):
        """根据检查结果计算各表质量评分"""
        # 按表分组
        table_results = {}
        for r in results:
            key = (r["target_db"], r["target_table"])
            if key not in table_results:
                table_results[key] = {"passed": 0, "failed": 0, "total": 0}
            table_results[key]["total"] += 1
            if r["is_passed"]:
                table_results[key]["passed"] += 1
            else:
                table_results[key]["failed"] += 1

        today = date.today().isoformat()
        for (db_name, table_name), counts in table_results.items():
            score = (counts["passed"] / counts["total"] * 100) if counts["total"] > 0 else 0

            # 判断分层
            if "ods" in db_name:
                layer = "ODS"
            elif "dwd" in db_name:
                layer = "DWD"
            elif "dws" in db_name:
                layer = "DWS"
            elif "ads" in db_name:
                layer = "ADS"
            else:
                layer = "OTHER"

            self.db.upsert_table_quality_score({
                "db_name": db_name,
                "table_name": table_name,
                "layer": layer,
                "score": round(score, 2),
                "total_rules": counts["total"],
                "passed_rules": counts["passed"],
                "failed_rules": counts["failed"],
                "score_date": today
            })

        self.logger.info(f"已更新 {len(table_results)} 张表的质量评分")
