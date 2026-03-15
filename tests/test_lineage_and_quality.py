"""血缘解析与质量检查 - 单元测试
   不依赖 MySQL/Hive 连接, 纯本地可执行
"""
import os
import sys
import unittest
import tempfile
import shutil

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.lineage.parser import SQLLineageParser, USE_SQLLINEAGE
from src.quality.checks import QualityChecks
from src.lineage.regex_parser import RegexLineageRunner


class TestRegexParser(unittest.TestCase):
    """Regex回退解析器测试"""

    def test_simple_insert_select(self):
        sql = "INSERT OVERWRITE TABLE dwd.t1 SELECT a.id FROM ods.t2 a JOIN ods.t3 b ON a.id=b.id"
        runner = RegexLineageRunner(sql)
        self.assertIn('ods.t2', runner.source_tables())
        self.assertIn('ods.t3', runner.source_tables())
        self.assertIn('dwd.t1', runner.target_tables())

    def test_insert_into(self):
        sql = "INSERT INTO dwd_credit.dwd_loan SELECT * FROM ods_credit.ods_loan"
        runner = RegexLineageRunner(sql)
        self.assertEqual(runner.target_tables(), ['dwd_credit.dwd_loan'])
        self.assertEqual(runner.source_tables(), ['ods_credit.ods_loan'])

    def test_multi_join(self):
        sql = """
            INSERT OVERWRITE TABLE dws.summary
            SELECT u.id, l.amt, r.cnt
            FROM dwd.user u
            JOIN dwd.loan l ON u.id = l.uid
            LEFT JOIN dwd.repay r ON u.id = r.uid
        """
        runner = RegexLineageRunner(sql)
        sources = set(runner.source_tables())
        self.assertEqual(sources, {'dwd.loan', 'dwd.repay', 'dwd.user'})
        self.assertEqual(runner.target_tables(), ['dws.summary'])

    def test_comment_removal(self):
        sql = """
            -- This is a comment
            INSERT INTO dwd.t1
            /* multi-line comment */
            SELECT * FROM ods.t2
        """
        runner = RegexLineageRunner(sql)
        self.assertIn('ods.t2', runner.source_tables())
        self.assertIn('dwd.t1', runner.target_tables())


class TestSQLLineageParser(unittest.TestCase):
    """完整血缘解析器测试"""

    def setUp(self):
        self.test_dir = tempfile.mkdtemp()
        self.config = {
            "lineage": {
                "sql_dirs": [self.test_dir],
                "sql_extensions": [".sql"],
                "default_db": "default"
            },
            "logging": {"level": "WARNING", "log_dir": self.test_dir}
        }
        self.parser = SQLLineageParser(self.config)

    def tearDown(self):
        shutil.rmtree(self.test_dir)

    def _write_sql(self, filename, content):
        path = os.path.join(self.test_dir, filename)
        with open(path, 'w') as f:
            f.write(content)
        return path

    def test_simple_insert_select(self):
        self._write_sql("test1.sql", """
            INSERT OVERWRITE TABLE dwd_credit.dwd_loan_detail
            SELECT a.*, b.user_name
            FROM ods_credit.ods_loan_apply a
            LEFT JOIN ods_credit.ods_user_info b ON a.user_id = b.user_id;
        """)
        results = self.parser.parse_all()
        tbl = results['table_lineage']
        self.assertGreater(len(tbl), 0)
        sources = {(r['source_db'], r['source_table']) for r in tbl}
        targets = {(r['target_db'], r['target_table']) for r in tbl}
        self.assertIn(('ods_credit', 'ods_loan_apply'), sources)
        self.assertIn(('ods_credit', 'ods_user_info'), sources)
        self.assertIn(('dwd_credit', 'dwd_loan_detail'), targets)

    def test_multi_join(self):
        self._write_sql("test2.sql", """
            INSERT INTO dws_credit.dws_user_summary
            SELECT u.user_id, l.total_amount, r.overdue_cnt
            FROM dwd_credit.dwd_user_profile u
            JOIN dwd_credit.dwd_loan_detail l ON u.user_id = l.user_id
            JOIN dwd_credit.dwd_repay_detail r ON u.user_id = r.user_id;
        """)
        results = self.parser.parse_all()
        sources = {(r['source_db'], r['source_table']) for r in results['table_lineage']}
        self.assertEqual(len(sources), 3)

    def test_variable_replacement(self):
        self._write_sql("test3.sql", """
            INSERT OVERWRITE TABLE dwd_credit.dwd_test PARTITION (dt = '${bizdate}')
            SELECT * FROM ods_credit.ods_test WHERE dt = '${bizdate}';
        """)
        results = self.parser.parse_all()
        self.assertGreater(len(results['table_lineage']), 0)

    def test_empty_file(self):
        self._write_sql("empty.sql", "-- just a comment\n")
        results = self.parser.parse_all()
        self.assertEqual(len(results['table_lineage']), 0)

    def test_scan_sql_files(self):
        self._write_sql("a.sql", "SELECT 1;")
        self._write_sql("c.sql", "SELECT 3;")
        files = self.parser.scan_sql_files()
        self.assertEqual(len(files), 2)

    def test_dedup(self):
        self._write_sql("dup1.sql", "INSERT INTO dwd_credit.t1 SELECT * FROM ods_credit.t0;")
        self._write_sql("dup2.sql", "INSERT INTO dwd_credit.t1 SELECT * FROM ods_credit.t0;")
        results = self.parser.parse_all()
        keys = [(r['source_db'], r['source_table'], r['target_db'], r['target_table'])
                for r in results['table_lineage']]
        self.assertEqual(len(keys), len(set(keys)))

    def test_full_project_sql_parse(self):
        """解析项目真实ETL SQL脚本"""
        project_sql_dir = os.path.join(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
            "sql", "sample_hive_scripts"
        )
        if not os.path.isdir(project_sql_dir):
            self.skipTest("项目SQL目录不存在")

        config = {
            "lineage": {
                "sql_dirs": [project_sql_dir],
                "sql_extensions": [".sql"],
                "default_db": "default"
            },
            "logging": {"level": "WARNING", "log_dir": self.test_dir}
        }
        parser = SQLLineageParser(config)
        results = parser.parse_all()

        print(f"\n{'='*50}")
        print(f" 解析引擎: {'sqllineage' if USE_SQLLINEAGE else 'regex(回退)'}")
        print(f" 文件数:     {results['files_parsed']}")
        print(f" 表级血缘:   {len(results['table_lineage'])} 条")
        print(f" 字段级血缘: {len(results['column_lineage'])} 条")
        print(f"{'='*50}")
        for r in sorted(results['table_lineage'],
                       key=lambda x: (x['source_db'], x['target_db'])):
            print(f"  {r['source_db']}.{r['source_table']:<30s} -> {r['target_db']}.{r['target_table']}")

        source_dbs = {r['source_db'] for r in results['table_lineage']}
        target_dbs = {r['target_db'] for r in results['table_lineage']}
        self.assertTrue(any('ods' in db for db in source_dbs), "应有ODS层源表")
        self.assertTrue(any('dwd' in db for db in target_dbs), "应有DWD层目标表")
        self.assertGreater(len(results['table_lineage']), 5, "应至少有5条血缘")


class TestQualityChecks(unittest.TestCase):
    """质量检查SQL生成与评估测试"""

    def setUp(self):
        self.config = {"logging": {"level": "WARNING", "log_dir": "/tmp"}, "quality": {"engine": "hive"}}
        self.checks = QualityChecks(self.config)

    def test_null_rate_sql(self):
        rule = {"id": 1, "rule_name": "t", "rule_type": "null_rate",
                "target_db": "ods_credit", "target_table": "ods_user_info",
                "target_column": "phone", "severity": "WARNING",
                "rule_params": '{"column": "phone", "threshold": 0.05}'}
        sql = self.checks.build_check_sql(rule)
        self.assertIn("phone", sql)
        self.assertIn("ods_credit.ods_user_info", sql)

    def test_pk_dup_sql(self):
        rule = {"id": 2, "rule_name": "t", "rule_type": "pk_dup",
                "target_db": "ods_credit", "target_table": "ods_loan_apply",
                "target_column": "apply_id", "severity": "CRITICAL",
                "rule_params": '{"column": "apply_id"}'}
        sql = self.checks.build_check_sql(rule)
        self.assertIn("DISTINCT", sql.upper())

    def test_eval_null_rate_pass(self):
        rule = {"id": 1, "rule_name": "t", "rule_type": "null_rate",
                "target_db": "d", "target_table": "t", "target_column": "c", "severity": "W",
                "rule_params": '{"column": "c", "threshold": 0.05}'}
        r = self.checks.evaluate_result(rule, [{"total_cnt": 1000, "null_cnt": 10, "null_rate": 0.01}])
        self.assertEqual(r["is_passed"], 1)

    def test_eval_null_rate_fail(self):
        rule = {"id": 1, "rule_name": "t", "rule_type": "null_rate",
                "target_db": "d", "target_table": "t", "target_column": "c", "severity": "W",
                "rule_params": '{"column": "c", "threshold": 0.05}'}
        r = self.checks.evaluate_result(rule, [{"total_cnt": 1000, "null_cnt": 200, "null_rate": 0.20}])
        self.assertEqual(r["is_passed"], 0)

    def test_eval_pk_dup_pass(self):
        rule = {"id": 2, "rule_name": "t", "rule_type": "pk_dup",
                "target_db": "d", "target_table": "t", "target_column": "id", "severity": "C",
                "rule_params": '{"column": "id"}'}
        r = self.checks.evaluate_result(rule, [{"total_cnt": 5000, "distinct_cnt": 5000, "dup_cnt": 0}])
        self.assertEqual(r["is_passed"], 1)

    def test_eval_pk_dup_fail(self):
        rule = {"id": 2, "rule_name": "t", "rule_type": "pk_dup",
                "target_db": "d", "target_table": "t", "target_column": "id", "severity": "C",
                "rule_params": '{"column": "id"}'}
        r = self.checks.evaluate_result(rule, [{"total_cnt": 5000, "distinct_cnt": 4990, "dup_cnt": 10}])
        self.assertEqual(r["is_passed"], 0)
        self.assertEqual(r["check_value"], 10)

    def test_eval_custom_sql_pass(self):
        rule = {"id": 3, "rule_name": "t", "rule_type": "custom_sql",
                "target_db": "d", "target_table": "t", "target_column": None, "severity": "C",
                "rule_params": '{"sql": "SELECT 0", "operator": "eq", "expected": 0}'}
        r = self.checks.evaluate_result(rule, [{"cnt": 0}])
        self.assertEqual(r["is_passed"], 1)

    def test_eval_custom_sql_fail(self):
        rule = {"id": 3, "rule_name": "t", "rule_type": "custom_sql",
                "target_db": "d", "target_table": "t", "target_column": None, "severity": "C",
                "rule_params": '{"sql": "SELECT 5", "operator": "eq", "expected": 0}'}
        r = self.checks.evaluate_result(rule, [{"cnt": 5}])
        self.assertEqual(r["is_passed"], 0)

    def test_eval_empty_result(self):
        rule = {"id": 1, "rule_name": "t", "rule_type": "null_rate",
                "target_db": "d", "target_table": "t", "target_column": "c", "severity": "W",
                "rule_params": '{"column": "c", "threshold": 0.05}'}
        r = self.checks.evaluate_result(rule, [])
        self.assertEqual(r["is_passed"], 0)

    def test_eval_volume_pass(self):
        rule = {"id": 4, "rule_name": "t", "rule_type": "volume_fluctuation",
                "target_db": "d", "target_table": "t", "target_column": None, "severity": "W",
                "rule_params": '{"fluctuation_threshold": 0.3}'}
        r = self.checks.evaluate_result(rule, [{"row_count": 10000}])
        self.assertEqual(r["is_passed"], 1)

    def test_eval_volume_fail_empty(self):
        rule = {"id": 4, "rule_name": "t", "rule_type": "volume_fluctuation",
                "target_db": "d", "target_table": "t", "target_column": None, "severity": "W",
                "rule_params": '{"fluctuation_threshold": 0.3}'}
        r = self.checks.evaluate_result(rule, [{"row_count": 0}])
        self.assertEqual(r["is_passed"], 0)


class TestImpactAnalyzerLocal(unittest.TestCase):
    """影响链分析本地测试(手动构建图, 不依赖DB)"""

    def _make_analyzer(self):
        from src.lineage.impact_analyzer import ImpactAnalyzer
        config = {"metadata_db": {}, "logging": {"level": "WARNING", "log_dir": "/tmp"}}
        a = ImpactAnalyzer(config)
        a._graph = {
            "ods_credit.ods_user_info": ["dwd_credit.dwd_loan_detail", "dwd_credit.dwd_user_credit_profile"],
            "ods_credit.ods_loan_apply": ["dwd_credit.dwd_loan_detail"],
            "dwd_credit.dwd_loan_detail": ["dws_credit.dws_user_loan_summary"],
            "dwd_credit.dwd_user_credit_profile": ["dws_credit.dws_user_loan_summary"],
            "dws_credit.dws_user_loan_summary": ["ads_credit.ads_risk_dashboard"],
        }
        a._reverse_graph = {
            "dwd_credit.dwd_loan_detail": ["ods_credit.ods_user_info", "ods_credit.ods_loan_apply"],
            "dwd_credit.dwd_user_credit_profile": ["ods_credit.ods_user_info"],
            "dws_credit.dws_user_loan_summary": ["dwd_credit.dwd_loan_detail", "dwd_credit.dwd_user_credit_profile"],
            "ads_credit.ads_risk_dashboard": ["dws_credit.dws_user_loan_summary"],
        }
        return a

    def test_downstream_bfs(self):
        a = self._make_analyzer()
        downstream = a.get_all_downstream("ods_credit", "ods_user_info")
        tables = {d["table"] for d in downstream}
        self.assertIn("dwd_credit.dwd_loan_detail", tables)
        self.assertIn("dws_credit.dws_user_loan_summary", tables)
        self.assertIn("ads_credit.ads_risk_dashboard", tables)
        # 深度
        for d in downstream:
            if d["table"] == "dwd_credit.dwd_loan_detail":
                self.assertEqual(d["depth"], 1)
            if d["table"] == "ads_credit.ads_risk_dashboard":
                self.assertEqual(d["depth"], 3)

    def test_upstream_bfs(self):
        a = self._make_analyzer()
        upstream = a.get_all_upstream("ads_credit", "ads_risk_dashboard")
        tables = {u["table"] for u in upstream}
        self.assertIn("dws_credit.dws_user_loan_summary", tables)
        self.assertIn("ods_credit.ods_user_info", tables)

    def test_dag_export(self):
        from src.lineage.impact_analyzer import ImpactAnalyzer
        config = {"metadata_db": {}, "logging": {"level": "WARNING", "log_dir": "/tmp"}}
        a = ImpactAnalyzer(config)
        a._graph = {"a.b": ["c.d"]}

        class MockDB:
            def get_table_lineage_all(self):
                return [{"source_db": "ods_credit", "source_table": "t1",
                         "target_db": "dwd_credit", "target_table": "t2"}]
        a.db = MockDB()

        dag = a.get_lineage_dag_data()
        self.assertEqual(dag["node_count"], 2)
        self.assertEqual(dag["edge_count"], 1)
        layers = {n["layer"] for n in dag["nodes"]}
        self.assertIn("ODS", layers)
        self.assertIn("DWD", layers)


if __name__ == '__main__':
    print(f"解析引擎: {'sqllineage' if USE_SQLLINEAGE else 'regex (回退模式)'}")
    unittest.main(verbosity=2)
