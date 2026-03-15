"""MySQL元数据库客户端 - 负责血缘与质量数据的持久化"""
try:
    import pymysql
    from pymysql.cursors import DictCursor
    HAS_PYMYSQL = True
except ImportError:
    HAS_PYMYSQL = False
    DictCursor = None

from contextlib import contextmanager
from src.utils.logger import setup_logger


class MetaDBClient:
    """MySQL元数据库操作封装"""

    def __init__(self, config: dict):
        self.db_cfg = config["metadata_db"]
        self.logger = setup_logger("meta_db", config)

    @contextmanager
    def get_conn(self):
        """获取数据库连接(上下文管理器)"""
        if not HAS_PYMYSQL:
            raise ImportError("pymysql未安装, 请执行: pip install pymysql")
        conn = pymysql.connect(
            host=self.db_cfg["host"],
            port=self.db_cfg["port"],
            user=self.db_cfg["user"],
            password=self.db_cfg["password"],
            database=self.db_cfg["database"],
            charset=self.db_cfg.get("charset", "utf8mb4"),
            cursorclass=DictCursor,
            autocommit=False
        )
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    # ============== 血缘操作 ==============

    def upsert_table_lineage(self, records: list):
        """批量写入/更新表级血缘关系"""
        if not records:
            return
        sql = """
            INSERT INTO tbl_lineage (source_db, source_table, target_db, target_table, sql_file, sql_hash)
            VALUES (%(source_db)s, %(source_table)s, %(target_db)s, %(target_table)s, %(sql_file)s, %(sql_hash)s)
            ON DUPLICATE KEY UPDATE
                sql_file = VALUES(sql_file),
                sql_hash = VALUES(sql_hash),
                parsed_at = NOW()
        """
        with self.get_conn() as conn:
            with conn.cursor() as cur:
                cur.executemany(sql, records)
        self.logger.info(f"写入/更新 {len(records)} 条表级血缘")

    def upsert_column_lineage(self, records: list):
        """批量写入/更新字段级血缘关系"""
        if not records:
            return
        sql = """
            INSERT INTO col_lineage
                (source_db, source_table, source_column, target_db, target_table, target_column, transform_expr, sql_file)
            VALUES
                (%(source_db)s, %(source_table)s, %(source_column)s,
                 %(target_db)s, %(target_table)s, %(target_column)s,
                 %(transform_expr)s, %(sql_file)s)
            ON DUPLICATE KEY UPDATE
                transform_expr = VALUES(transform_expr),
                sql_file = VALUES(sql_file),
                parsed_at = NOW()
        """
        with self.get_conn() as conn:
            with conn.cursor() as cur:
                cur.executemany(sql, records)
        self.logger.info(f"写入/更新 {len(records)} 条字段级血缘")

    def clear_lineage(self):
        """清空血缘数据(全量重新解析前调用)"""
        with self.get_conn() as conn:
            with conn.cursor() as cur:
                cur.execute("TRUNCATE TABLE tbl_lineage")
                cur.execute("TRUNCATE TABLE col_lineage")
        self.logger.info("已清空血缘数据")

    def get_table_lineage_all(self) -> list:
        """获取所有表级血缘"""
        with self.get_conn() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT * FROM tbl_lineage ORDER BY id")
                return cur.fetchall()

    def get_downstream_tables(self, db_name: str, table_name: str) -> list:
        """获取指定表的直接下游表"""
        sql = """
            SELECT target_db, target_table, sql_file
            FROM tbl_lineage
            WHERE source_db = %s AND source_table = %s
        """
        with self.get_conn() as conn:
            with conn.cursor() as cur:
                cur.execute(sql, (db_name, table_name))
                return cur.fetchall()

    def get_upstream_tables(self, db_name: str, table_name: str) -> list:
        """获取指定表的直接上游表"""
        sql = """
            SELECT source_db, source_table, sql_file
            FROM tbl_lineage
            WHERE target_db = %s AND target_table = %s
        """
        with self.get_conn() as conn:
            with conn.cursor() as cur:
                cur.execute(sql, (db_name, table_name))
                return cur.fetchall()

    # ============== 质量规则操作 ==============

    def get_enabled_rules(self, target_db: str = None) -> list:
        """获取所有启用的质量规则"""
        sql = "SELECT * FROM quality_rule WHERE is_enabled = 1"
        params = []
        if target_db:
            sql += " AND target_db = %s"
            params.append(target_db)
        sql += " ORDER BY severity DESC, id"
        with self.get_conn() as conn:
            with conn.cursor() as cur:
                cur.execute(sql, params)
                return cur.fetchall()

    def insert_check_result(self, result: dict):
        """写入单条质量检查结果"""
        sql = """
            INSERT INTO quality_check_result
                (rule_id, rule_name, rule_type, target_db, target_table, target_column,
                 check_value, threshold_value, is_passed, severity, detail_msg, check_date)
            VALUES
                (%(rule_id)s, %(rule_name)s, %(rule_type)s, %(target_db)s, %(target_table)s,
                 %(target_column)s, %(check_value)s, %(threshold_value)s, %(is_passed)s,
                 %(severity)s, %(detail_msg)s, %(check_date)s)
        """
        with self.get_conn() as conn:
            with conn.cursor() as cur:
                cur.execute(sql, result)

    def batch_insert_check_results(self, results: list):
        """批量写入质量检查结果"""
        if not results:
            return
        sql = """
            INSERT INTO quality_check_result
                (rule_id, rule_name, rule_type, target_db, target_table, target_column,
                 check_value, threshold_value, is_passed, severity, detail_msg, check_date)
            VALUES
                (%(rule_id)s, %(rule_name)s, %(rule_type)s, %(target_db)s, %(target_table)s,
                 %(target_column)s, %(check_value)s, %(threshold_value)s, %(is_passed)s,
                 %(severity)s, %(detail_msg)s, %(check_date)s)
        """
        with self.get_conn() as conn:
            with conn.cursor() as cur:
                cur.executemany(sql, results)
        self.logger.info(f"写入 {len(results)} 条质量检查结果")

    def upsert_table_quality_score(self, score: dict):
        """写入/更新表质量评分"""
        sql = """
            INSERT INTO table_quality_score
                (db_name, table_name, layer, score, total_rules, passed_rules, failed_rules, score_date)
            VALUES
                (%(db_name)s, %(table_name)s, %(layer)s, %(score)s, %(total_rules)s,
                 %(passed_rules)s, %(failed_rules)s, %(score_date)s)
            ON DUPLICATE KEY UPDATE
                score = VALUES(score),
                total_rules = VALUES(total_rules),
                passed_rules = VALUES(passed_rules),
                failed_rules = VALUES(failed_rules),
                scored_at = NOW()
        """
        with self.get_conn() as conn:
            with conn.cursor() as cur:
                cur.execute(sql, score)

    # ============== 告警操作 ==============

    def insert_alert(self, alert: dict):
        """写入告警记录"""
        sql = """
            INSERT INTO alert_log
                (rule_id, rule_name, target_db, target_table, severity, alert_type, alert_content)
            VALUES
                (%(rule_id)s, %(rule_name)s, %(target_db)s, %(target_table)s,
                 %(severity)s, %(alert_type)s, %(alert_content)s)
        """
        with self.get_conn() as conn:
            with conn.cursor() as cur:
                cur.execute(sql, alert)

    # ============== 表注册操作 ==============

    def upsert_table_registry(self, records: list):
        """批量注册/更新数仓表"""
        if not records:
            return
        sql = """
            INSERT INTO dw_table_registry
                (db_name, table_name, layer, table_comment, owner, col_count, row_count, partition_col)
            VALUES
                (%(db_name)s, %(table_name)s, %(layer)s, %(table_comment)s,
                 %(owner)s, %(col_count)s, %(row_count)s, %(partition_col)s)
            ON DUPLICATE KEY UPDATE
                table_comment = VALUES(table_comment),
                col_count = VALUES(col_count),
                row_count = VALUES(row_count),
                partition_col = VALUES(partition_col),
                updated_at = NOW()
        """
        with self.get_conn() as conn:
            with conn.cursor() as cur:
                cur.executemany(sql, records)
        self.logger.info(f"注册/更新 {len(records)} 张表")

    # ============== 统计查询 ==============

    def get_lineage_stats(self) -> dict:
        """获取血缘统计概览"""
        with self.get_conn() as conn:
            with conn.cursor() as cur:
                stats = {}
                cur.execute("SELECT COUNT(*) AS cnt FROM tbl_lineage")
                stats["table_lineage_count"] = cur.fetchone()["cnt"]
                cur.execute("SELECT COUNT(*) AS cnt FROM col_lineage")
                stats["column_lineage_count"] = cur.fetchone()["cnt"]
                cur.execute("SELECT COUNT(DISTINCT CONCAT(source_db,'.',source_table)) AS cnt FROM tbl_lineage")
                stats["source_table_count"] = cur.fetchone()["cnt"]
                cur.execute("SELECT COUNT(DISTINCT CONCAT(target_db,'.',target_table)) AS cnt FROM tbl_lineage")
                stats["target_table_count"] = cur.fetchone()["cnt"]
                return stats
