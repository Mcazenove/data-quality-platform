"""SQL血缘解析模块 - 基于sqllineage自动解析Hive SQL脚本"""
import os
import re
import hashlib
from typing import List, Dict, Tuple, Optional

try:
    from sqllineage.runner import LineageRunner
    USE_SQLLINEAGE = True
except ImportError:
    from src.lineage.regex_parser import RegexLineageRunner as LineageRunner
    USE_SQLLINEAGE = False

from src.utils.logger import setup_logger


class SQLLineageParser:
    """SQL血缘解析器

    功能:
    1. 扫描指定目录下的SQL/HQL脚本
    2. 使用sqllineage解析表级与字段级血缘
    3. 返回结构化的血缘关系数据
    """

    def __init__(self, config: dict):
        self.config = config
        self.lineage_cfg = config.get("lineage", {})
        self.sql_dirs = self.lineage_cfg.get("sql_dirs", [])
        self.sql_extensions = self.lineage_cfg.get("sql_extensions", [".sql", ".hql"])
        self.default_db = self.lineage_cfg.get("default_db", "default")
        self.logger = setup_logger("lineage_parser", config)
        if USE_SQLLINEAGE:
            self.logger.info("血缘解析引擎: sqllineage (精确模式)")
        else:
            self.logger.info("血缘解析引擎: regex (回退模式, 建议安装sqllineage)")

    def scan_sql_files(self) -> List[str]:
        """扫描配置目录下的所有SQL文件"""
        sql_files = []
        for sql_dir in self.sql_dirs:
            if not os.path.isdir(sql_dir):
                self.logger.warning(f"SQL目录不存在, 跳过: {sql_dir}")
                continue
            for root, _, files in os.walk(sql_dir):
                for f in sorted(files):
                    if any(f.endswith(ext) for ext in self.sql_extensions):
                        sql_files.append(os.path.join(root, f))
        self.logger.info(f"扫描到 {len(sql_files)} 个SQL文件")
        return sql_files

    def _preprocess_sql(self, sql_text: str) -> str:
        """预处理SQL: 去注释、替换变量占位符"""
        # 移除单行注释
        sql_text = re.sub(r'--.*$', '', sql_text, flags=re.MULTILINE)
        # 移除多行注释
        sql_text = re.sub(r'/\*.*?\*/', '', sql_text, flags=re.DOTALL)
        # 替换 ${bizdate} 等HiveQL变量
        sql_text = re.sub(r'\$\{[^}]+\}', "'2025-01-01'", sql_text)
        # 移除 PARTITIONED BY / STORED AS 等DDL子句(不影响血缘)
        sql_text = re.sub(r'PARTITIONED\s+BY\s*\([^)]+\)', '', sql_text, flags=re.IGNORECASE)
        sql_text = re.sub(r'STORED\s+AS\s+\w+', '', sql_text, flags=re.IGNORECASE)
        sql_text = re.sub(r'COMMENT\s+\'[^\']*\'', '', sql_text, flags=re.IGNORECASE)
        return sql_text.strip()

    def _split_statements(self, sql_text: str) -> List[str]:
        """将SQL文本拆分为独立语句"""
        statements = []
        current = []
        for line in sql_text.split('\n'):
            stripped = line.strip()
            if not stripped:
                continue
            current.append(line)
            if stripped.endswith(';'):
                stmt = '\n'.join(current).strip().rstrip(';').strip()
                if stmt:
                    statements.append(stmt)
                current = []
        # 最后一条可能没分号
        if current:
            stmt = '\n'.join(current).strip().rstrip(';').strip()
            if stmt:
                statements.append(stmt)
        return statements

    def _parse_table_name(self, table_str: str) -> Tuple[str, str]:
        """解析表名为 (db, table) 元组"""
        table_str = str(table_str).strip('<>').strip()
        if '.' in table_str:
            parts = table_str.split('.')
            return parts[0].strip(), parts[1].strip()
        return self.default_db, table_str.strip()

    def _file_hash(self, filepath: str) -> str:
        """计算文件MD5"""
        with open(filepath, 'rb') as f:
            return hashlib.md5(f.read()).hexdigest()

    def parse_file(self, filepath: str) -> Dict:
        """解析单个SQL文件, 返回表级和字段级血缘"""
        self.logger.info(f"解析文件: {filepath}")
        result = {
            "file": filepath,
            "hash": self._file_hash(filepath),
            "table_lineage": [],
            "column_lineage": []
        }

        try:
            with open(filepath, 'r', encoding='utf-8') as f:
                raw_sql = f.read()
        except Exception as e:
            self.logger.error(f"读取文件失败 {filepath}: {e}")
            return result

        processed = self._preprocess_sql(raw_sql)
        statements = self._split_statements(processed)
        self.logger.info(f"  文件包含 {len(statements)} 条语句")

        for i, stmt in enumerate(statements):
            # 跳过DDL (CREATE TABLE等不产生数据流转血缘)
            stmt_upper = stmt.strip().upper()
            if stmt_upper.startswith('CREATE') and 'AS' not in stmt_upper.split('SELECT')[0] if 'SELECT' in stmt_upper else True:
                if 'INSERT' not in stmt_upper and 'SELECT' not in stmt_upper:
                    continue

            try:
                runner = LineageRunner(stmt)

                # 表级血缘
                source_tables = runner.source_tables
                target_tables = runner.target_tables

                for src in source_tables:
                    src_db, src_tbl = self._parse_table_name(src)
                    for tgt in target_tables:
                        tgt_db, tgt_tbl = self._parse_table_name(tgt)
                        result["table_lineage"].append({
                            "source_db": src_db,
                            "source_table": src_tbl,
                            "target_db": tgt_db,
                            "target_table": tgt_tbl,
                            "sql_file": filepath,
                            "sql_hash": result["hash"]
                        })

                # 字段级血缘
                try:
                    col_lineage = runner.get_column_lineage()
                    for lineage_tuple in col_lineage:
                        if len(lineage_tuple) >= 2:
                            # lineage_tuple = (src_col, ..., tgt_col)
                            src_col = lineage_tuple[0]
                            tgt_col = lineage_tuple[-1]

                            src_col_str = str(src_col)
                            tgt_col_str = str(tgt_col)

                            # 解析 db.table.column 格式
                            src_parts = src_col_str.strip('<>').split('.')
                            tgt_parts = tgt_col_str.strip('<>').split('.')

                            if len(src_parts) >= 3:
                                s_db, s_tbl, s_col = src_parts[0], src_parts[1], '.'.join(src_parts[2:])
                            elif len(src_parts) == 2:
                                s_db, s_tbl, s_col = self.default_db, src_parts[0], src_parts[1]
                            else:
                                continue

                            if len(tgt_parts) >= 3:
                                t_db, t_tbl, t_col = tgt_parts[0], tgt_parts[1], '.'.join(tgt_parts[2:])
                            elif len(tgt_parts) == 2:
                                t_db, t_tbl, t_col = self.default_db, tgt_parts[0], tgt_parts[1]
                            else:
                                continue

                            result["column_lineage"].append({
                                "source_db": s_db,
                                "source_table": s_tbl,
                                "source_column": s_col,
                                "target_db": t_db,
                                "target_table": t_tbl,
                                "target_column": t_col,
                                "transform_expr": None,
                                "sql_file": filepath
                            })
                except Exception as e:
                    self.logger.debug(f"  语句{i}字段级血缘解析异常(可忽略): {e}")

            except Exception as e:
                self.logger.warning(f"  语句{i}解析失败: {e}")
                continue

        self.logger.info(
            f"  解析结果: 表级血缘={len(result['table_lineage'])}条, "
            f"字段级血缘={len(result['column_lineage'])}条"
        )
        return result

    def parse_all(self) -> Dict:
        """解析所有SQL文件, 返回汇总结果"""
        all_results = {
            "table_lineage": [],
            "column_lineage": [],
            "files_parsed": 0,
            "files_failed": 0
        }

        sql_files = self.scan_sql_files()
        for filepath in sql_files:
            try:
                result = self.parse_file(filepath)
                all_results["table_lineage"].extend(result["table_lineage"])
                all_results["column_lineage"].extend(result["column_lineage"])
                all_results["files_parsed"] += 1
            except Exception as e:
                self.logger.error(f"文件解析异常 {filepath}: {e}")
                all_results["files_failed"] += 1

        # 去重
        seen_tbl = set()
        unique_tbl = []
        for rec in all_results["table_lineage"]:
            key = (rec["source_db"], rec["source_table"], rec["target_db"], rec["target_table"])
            if key not in seen_tbl:
                seen_tbl.add(key)
                unique_tbl.append(rec)
        all_results["table_lineage"] = unique_tbl

        seen_col = set()
        unique_col = []
        for rec in all_results["column_lineage"]:
            key = (rec["source_db"], rec["source_table"], rec["source_column"],
                   rec["target_db"], rec["target_table"], rec["target_column"])
            if key not in seen_col:
                seen_col.add(key)
                unique_col.append(rec)
        all_results["column_lineage"] = unique_col

        self.logger.info(
            f"全量解析完成: 文件={all_results['files_parsed']}, "
            f"表级血缘={len(all_results['table_lineage'])}条, "
            f"字段级血缘={len(all_results['column_lineage'])}条"
        )
        return all_results
