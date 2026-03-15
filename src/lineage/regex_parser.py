"""轻量级SQL血缘解析器(正则回退方案)

当 sqllineage 未安装时, 使用正则表达式解析基本的表级血缘。
功能覆盖: INSERT INTO ... SELECT ... FROM / JOIN 语句。
"""
import re
from typing import List, Tuple, Set


class RegexLineageRunner:
    """基于正则的SQL血缘提取(sqllineage兼容接口)"""

    def __init__(self, sql: str, dialect: str = "non_validating"):
        self.sql = self._normalize(sql)
        self._sources: Set[str] = set()
        self._targets: Set[str] = set()
        self._parse()

    def _normalize(self, sql: str) -> str:
        """规范化SQL文本"""
        sql = re.sub(r'--.*$', '', sql, flags=re.MULTILINE)
        sql = re.sub(r'/\*.*?\*/', '', sql, flags=re.DOTALL)
        sql = re.sub(r'\s+', ' ', sql).strip()
        return sql

    def _extract_table_name(self, raw: str) -> str:
        """清理表名"""
        raw = raw.strip().strip('`').strip('"').strip("'")
        raw = re.sub(r'\s+PARTITION\s*\(.*?\)', '', raw, flags=re.IGNORECASE)
        return raw.strip()

    def _parse(self):
        sql_upper = self.sql.upper()

        # 1. 提取目标表: INSERT INTO/OVERWRITE TABLE xxx
        target_patterns = [
            r'INSERT\s+(?:OVERWRITE|INTO)\s+TABLE\s+([\w.]+)',
            r'INSERT\s+(?:OVERWRITE|INTO)\s+([\w.]+)',
            r'CREATE\s+TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?([\w.]+)\s+AS',
        ]
        for pat in target_patterns:
            matches = re.findall(pat, self.sql, re.IGNORECASE)
            for m in matches:
                tbl = self._extract_table_name(m)
                if tbl and not self._is_keyword(tbl):
                    self._targets.add(tbl)

        # 2. 提取源表: FROM xxx / JOIN xxx
        from_pattern = r'(?:FROM|JOIN)\s+([\w.]+)'
        matches = re.findall(from_pattern, self.sql, re.IGNORECASE)
        for m in matches:
            tbl = self._extract_table_name(m)
            if tbl and not self._is_keyword(tbl) and tbl not in self._targets:
                self._sources.add(tbl)

        # 移除子查询别名等非表名
        keywords_to_remove = {'SELECT', 'WHERE', 'GROUP', 'ORDER', 'HAVING',
                              'UNION', 'LIMIT', 'SET', 'VALUES', 'INTO',
                              'LATERAL', 'EXPLODE', 'DUAL', 'TABLE'}
        self._sources = {s for s in self._sources if s.upper() not in keywords_to_remove}

    def _is_keyword(self, name: str) -> bool:
        """检查是否是SQL关键字"""
        keywords = {'SELECT', 'FROM', 'WHERE', 'JOIN', 'LEFT', 'RIGHT', 'INNER',
                    'OUTER', 'CROSS', 'ON', 'AND', 'OR', 'NOT', 'IN', 'EXISTS',
                    'CASE', 'WHEN', 'THEN', 'ELSE', 'END', 'AS', 'TABLE', 'INTO',
                    'INSERT', 'UPDATE', 'DELETE', 'CREATE', 'DROP', 'ALTER',
                    'GROUP', 'ORDER', 'BY', 'HAVING', 'LIMIT', 'UNION', 'ALL',
                    'SET', 'VALUES', 'NULL', 'TRUE', 'FALSE', 'IF', 'PARTITION',
                    'OVERWRITE', 'LATERAL', 'EXPLODE', 'DUAL'}
        return name.upper() in keywords

    def source_tables(self) -> List[str]:
        return sorted(self._sources)

    def target_tables(self) -> List[str]:
        return sorted(self._targets)

    def get_column_lineage(self) -> List[Tuple]:
        """正则模式不支持字段级血缘, 返回空"""
        return []
