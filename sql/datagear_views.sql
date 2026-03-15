-- ============================================================
-- DataGear 监控看板 SQL 视图
-- 用于在DataGear中创建数据集和看板图表
-- ============================================================
USE lineage_meta;

-- -----------------------------------------------------------
-- 视图1: 各层质量评分概览 (用于评分仪表盘)
-- -----------------------------------------------------------
DROP VIEW IF EXISTS v_quality_score_overview;
CREATE VIEW v_quality_score_overview AS
SELECT
    layer,
    COUNT(*) AS table_count,
    ROUND(AVG(score), 1) AS avg_score,
    MIN(score) AS min_score,
    MAX(score) AS max_score,
    SUM(passed_rules) AS total_passed,
    SUM(failed_rules) AS total_failed,
    SUM(total_rules) AS total_rules,
    ROUND(SUM(passed_rules) / NULLIF(SUM(total_rules), 0) * 100, 1) AS pass_rate,
    score_date
FROM table_quality_score
WHERE score_date = CURDATE()
GROUP BY layer, score_date
ORDER BY FIELD(layer, 'ODS', 'DWD', 'DWS', 'ADS');

-- -----------------------------------------------------------
-- 视图2: 各表质量评分明细 (用于质量评分表格)
-- -----------------------------------------------------------
DROP VIEW IF EXISTS v_table_score_detail;
CREATE VIEW v_table_score_detail AS
SELECT
    tqs.layer,
    tqs.db_name,
    tqs.table_name,
    CONCAT(tqs.db_name, '.', tqs.table_name) AS full_table_name,
    tqs.score,
    CASE
        WHEN tqs.score >= 90 THEN '优秀'
        WHEN tqs.score >= 70 THEN '良好'
        WHEN tqs.score >= 50 THEN '警告'
        ELSE '严重'
    END AS score_level,
    tqs.total_rules,
    tqs.passed_rules,
    tqs.failed_rules,
    tqs.score_date,
    tqs.scored_at
FROM table_quality_score tqs
WHERE tqs.score_date = CURDATE()
ORDER BY tqs.score ASC;

-- -----------------------------------------------------------
-- 视图3: 质量检查结果(含不通过详情)
-- -----------------------------------------------------------
DROP VIEW IF EXISTS v_check_result_detail;
CREATE VIEW v_check_result_detail AS
SELECT
    qcr.id,
    qcr.rule_name,
    qcr.rule_type,
    CONCAT(qcr.target_db, '.', qcr.target_table) AS full_table_name,
    qcr.target_column,
    qcr.check_value,
    qcr.threshold_value,
    CASE WHEN qcr.is_passed = 1 THEN '通过' ELSE '不通过' END AS check_status,
    qcr.severity,
    qcr.detail_msg,
    qcr.check_date,
    qcr.checked_at
FROM quality_check_result qcr
WHERE qcr.check_date = CURDATE()
ORDER BY qcr.is_passed ASC, qcr.severity DESC;

-- -----------------------------------------------------------
-- 视图4: 告警统计 (用于告警趋势图)
-- -----------------------------------------------------------
DROP VIEW IF EXISTS v_alert_stats;
CREATE VIEW v_alert_stats AS
SELECT
    DATE(alert_time) AS alert_date,
    severity,
    COUNT(*) AS alert_count
FROM alert_log
WHERE alert_time >= DATE_SUB(CURDATE(), INTERVAL 30 DAY)
GROUP BY DATE(alert_time), severity
ORDER BY alert_date DESC, severity;

-- -----------------------------------------------------------
-- 视图5: 血缘关系汇总 (用于血缘DAG图)
-- -----------------------------------------------------------
DROP VIEW IF EXISTS v_lineage_summary;
CREATE VIEW v_lineage_summary AS
SELECT
    tl.id,
    CONCAT(tl.source_db, '.', tl.source_table) AS source_full_name,
    CONCAT(tl.target_db, '.', tl.target_table) AS target_full_name,
    tl.source_db,
    tl.source_table,
    tl.target_db,
    tl.target_table,
    CASE
        WHEN tl.source_db LIKE '%ods%' THEN 'ODS'
        WHEN tl.source_db LIKE '%dwd%' THEN 'DWD'
        WHEN tl.source_db LIKE '%dws%' THEN 'DWS'
        WHEN tl.source_db LIKE '%ads%' THEN 'ADS'
        ELSE 'OTHER'
    END AS source_layer,
    CASE
        WHEN tl.target_db LIKE '%ods%' THEN 'ODS'
        WHEN tl.target_db LIKE '%dwd%' THEN 'DWD'
        WHEN tl.target_db LIKE '%dws%' THEN 'DWS'
        WHEN tl.target_db LIKE '%ads%' THEN 'ADS'
        ELSE 'OTHER'
    END AS target_layer,
    tl.sql_file
FROM tbl_lineage tl
ORDER BY source_layer, target_layer;

-- -----------------------------------------------------------
-- 视图6: 质量评分历史趋势
-- -----------------------------------------------------------
DROP VIEW IF EXISTS v_score_trend;
CREATE VIEW v_score_trend AS
SELECT
    score_date,
    layer,
    ROUND(AVG(score), 1) AS avg_score,
    COUNT(*) AS table_count
FROM table_quality_score
WHERE score_date >= DATE_SUB(CURDATE(), INTERVAL 30 DAY)
GROUP BY score_date, layer
ORDER BY score_date, FIELD(layer, 'ODS', 'DWD', 'DWS', 'ADS');

-- -----------------------------------------------------------
-- 视图7: 规则类型分布统计
-- -----------------------------------------------------------
DROP VIEW IF EXISTS v_rule_type_distribution;
CREATE VIEW v_rule_type_distribution AS
SELECT
    rule_type,
    CASE rule_type
        WHEN 'null_rate' THEN '空值率检测'
        WHEN 'pk_dup' THEN '主键唯一性'
        WHEN 'volume_fluctuation' THEN '数据量波动'
        WHEN 'partition_timeliness' THEN '分区时效性'
        WHEN 'custom_sql' THEN '自定义SQL'
        ELSE rule_type
    END AS rule_type_name,
    COUNT(*) AS rule_count,
    SUM(is_enabled) AS enabled_count,
    SUM(CASE WHEN severity = 'CRITICAL' THEN 1 ELSE 0 END) AS critical_count,
    SUM(CASE WHEN severity = 'WARNING' THEN 1 ELSE 0 END) AS warning_count
FROM quality_rule
GROUP BY rule_type
ORDER BY rule_count DESC;

-- -----------------------------------------------------------
-- 视图8: 数仓表注册汇总
-- -----------------------------------------------------------
DROP VIEW IF EXISTS v_table_registry_summary;
CREATE VIEW v_table_registry_summary AS
SELECT
    layer,
    COUNT(*) AS table_count,
    SUM(col_count) AS total_columns,
    SUM(row_count) AS total_rows,
    MAX(updated_at) AS last_updated
FROM dw_table_registry
GROUP BY layer
ORDER BY FIELD(layer, 'ODS', 'DWD', 'DWS', 'ADS');
