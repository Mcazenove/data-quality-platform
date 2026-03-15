-- ============================================================
-- 数仓血缘追踪与数据质量监控平台 - 元数据库初始化
-- Database: lineage_meta
-- ============================================================

CREATE DATABASE IF NOT EXISTS lineage_meta DEFAULT CHARSET utf8 COLLATE utf8_general_ci;
USE lineage_meta;

-- -----------------------------------------------------------
-- 1. 表级血缘关系 (Table-Level Lineage)
-- -----------------------------------------------------------
DROP TABLE IF EXISTS tbl_lineage;
CREATE TABLE tbl_lineage (
    id              BIGINT AUTO_INCREMENT PRIMARY KEY,
    source_db       VARCHAR(64)  NOT NULL COMMENT '上游库名',
    source_table    VARCHAR(128)  NOT NULL COMMENT '上游表名',
    target_db       VARCHAR(128)  NOT NULL COMMENT '下游库名',
    target_table    VARCHAR(128)  NOT NULL COMMENT '下游表名',
    sql_file        VARCHAR(256)  DEFAULT NULL COMMENT '来源SQL脚本路径',
    sql_hash        VARCHAR(64)   DEFAULT NULL COMMENT 'SQL文件MD5, 用于增量更新',
    parsed_at       DATETIME      NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE KEY uk_lineage (source_db, source_table, target_db, target_table),
    INDEX idx_source (source_db, source_table),
    INDEX idx_target (target_db, target_table)
) ENGINE=InnoDB COMMENT='表级血缘关系';

-- -----------------------------------------------------------
-- 2. 字段级血缘关系 (Column-Level Lineage)
-- -----------------------------------------------------------
DROP TABLE IF EXISTS col_lineage;
CREATE TABLE col_lineage (
    id              BIGINT AUTO_INCREMENT PRIMARY KEY,
    source_db       VARCHAR(128)  NOT NULL,
    source_table    VARCHAR(128)  NOT NULL,
    source_column   VARCHAR(128)  NOT NULL COMMENT '上游字段',
    target_db       VARCHAR(128)  NOT NULL,
    target_table    VARCHAR(128)  NOT NULL,
    target_column   VARCHAR(128)  NOT NULL COMMENT '下游字段',
    transform_expr  TEXT          DEFAULT NULL COMMENT '转换表达式',
    sql_file        VARCHAR(256)  DEFAULT NULL,
    parsed_at       DATETIME      NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE KEY uk_col_lineage (source_db, source_table, source_column,
                               target_db, target_table, target_column),
    INDEX idx_col_source (source_db, source_table, source_column),
    INDEX idx_col_target (target_db, target_table, target_column)
) ENGINE=InnoDB COMMENT='字段级血缘关系';

-- -----------------------------------------------------------
-- 3. 数仓表注册表 (Table Registry)
-- -----------------------------------------------------------
DROP TABLE IF EXISTS dw_table_registry;
CREATE TABLE dw_table_registry (
    id              BIGINT AUTO_INCREMENT PRIMARY KEY,
    db_name         VARCHAR(128)  NOT NULL COMMENT '库名',
    table_name      VARCHAR(128)  NOT NULL COMMENT '表名',
    layer           VARCHAR(16)   NOT NULL COMMENT '分层: ODS/DWD/DWS/ADS',
    table_comment   VARCHAR(256)  DEFAULT NULL COMMENT '表描述',
    owner           VARCHAR(64)   DEFAULT NULL COMMENT '负责人',
    col_count       INT           DEFAULT 0 COMMENT '字段数',
    row_count       BIGINT        DEFAULT 0 COMMENT '最新行数',
    partition_col   VARCHAR(128)  DEFAULT NULL COMMENT '分区字段',
    updated_at      DATETIME      NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    UNIQUE KEY uk_table (db_name, table_name)
) ENGINE=InnoDB COMMENT='数仓表注册表';

-- -----------------------------------------------------------
-- 4. 质量规则配置表 (Quality Rule Config)
-- -----------------------------------------------------------
DROP TABLE IF EXISTS quality_rule;
CREATE TABLE quality_rule (
    id              BIGINT AUTO_INCREMENT PRIMARY KEY,
    rule_name       VARCHAR(128)  NOT NULL COMMENT '规则名',
    rule_type       VARCHAR(32)   NOT NULL COMMENT '规则类型: null_rate/pk_dup/volume_fluctuation/partition_timeliness/custom_sql',
    target_db       VARCHAR(128)  NOT NULL,
    target_table    VARCHAR(128)  NOT NULL,
    target_column   VARCHAR(128)  DEFAULT NULL COMMENT '目标字段(可选)',
    rule_params     JSON          NOT NULL COMMENT '规则参数(JSON)',
    severity        VARCHAR(16)   NOT NULL DEFAULT 'WARNING' COMMENT 'CRITICAL/WARNING/INFO',
    is_enabled      TINYINT(1)    NOT NULL DEFAULT 1,
    created_at      DATETIME      NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at      DATETIME      NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    INDEX idx_target_table (target_db, target_table)
) ENGINE=InnoDB COMMENT='质量规则配置表';

-- -----------------------------------------------------------
-- 5. 质量检查结果表 (Quality Check Results)
-- -----------------------------------------------------------
DROP TABLE IF EXISTS quality_check_result;
CREATE TABLE quality_check_result (
    id              BIGINT AUTO_INCREMENT PRIMARY KEY,
    rule_id         BIGINT        NOT NULL COMMENT '关联规则ID',
    rule_name       VARCHAR(128)  NOT NULL,
    rule_type       VARCHAR(32)   NOT NULL,
    target_db       VARCHAR(128)  NOT NULL,
    target_table    VARCHAR(128)  NOT NULL,
    target_column   VARCHAR(128)  DEFAULT NULL,
    check_value     DOUBLE        DEFAULT NULL COMMENT '检测值(如空值率0.15)',
    threshold_value DOUBLE        DEFAULT NULL COMMENT '阈值',
    is_passed       TINYINT(1)    NOT NULL COMMENT '是否通过: 1通过 0不通过',
    severity        VARCHAR(16)   NOT NULL,
    detail_msg      TEXT          DEFAULT NULL COMMENT '详细信息',
    check_date      DATE          NOT NULL COMMENT '检查日期(分区)',
    checked_at      DATETIME      NOT NULL DEFAULT CURRENT_TIMESTAMP,
    INDEX idx_check_date (check_date),
    INDEX idx_rule (rule_id),
    INDEX idx_passed (is_passed, check_date)
) ENGINE=InnoDB COMMENT='质量检查结果';

-- -----------------------------------------------------------
-- 6. 表质量评分表 (Table Quality Score)
-- -----------------------------------------------------------
DROP TABLE IF EXISTS table_quality_score;
CREATE TABLE table_quality_score (
    id              BIGINT AUTO_INCREMENT PRIMARY KEY,
    db_name         VARCHAR(128)  NOT NULL,
    table_name      VARCHAR(128)  NOT NULL,
    layer           VARCHAR(16)   NOT NULL,
    score           DOUBLE        NOT NULL COMMENT '质量评分(0-100)',
    total_rules     INT           NOT NULL DEFAULT 0,
    passed_rules    INT           NOT NULL DEFAULT 0,
    failed_rules    INT           NOT NULL DEFAULT 0,
    score_date      DATE          NOT NULL,
    scored_at       DATETIME      NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE KEY uk_score (db_name, table_name, score_date),
    INDEX idx_score_date (score_date)
) ENGINE=InnoDB COMMENT='表质量评分';

-- -----------------------------------------------------------
-- 7. 告警记录表 (Alert Log)
-- -----------------------------------------------------------
DROP TABLE IF EXISTS alert_log;
CREATE TABLE alert_log (
    id              BIGINT AUTO_INCREMENT PRIMARY KEY,
    rule_id         BIGINT        NOT NULL,
    rule_name       VARCHAR(128)  NOT NULL,
    target_db       VARCHAR(128)  NOT NULL,
    target_table    VARCHAR(128)  NOT NULL,
    severity        VARCHAR(16)   NOT NULL,
    alert_type      VARCHAR(32)   NOT NULL COMMENT '告警方式: log/webhook/email',
    alert_content   TEXT          NOT NULL,
    is_sent         TINYINT(1)    NOT NULL DEFAULT 0,
    alert_time      DATETIME      NOT NULL DEFAULT CURRENT_TIMESTAMP,
    INDEX idx_alert_time (alert_time),
    INDEX idx_severity (severity, alert_time)
) ENGINE=InnoDB COMMENT='告警记录';

-- -----------------------------------------------------------
-- 8. 初始化：预置质量规则（基于项目一的信贷数仓表）
-- -----------------------------------------------------------

-- ODS层规则
INSERT INTO quality_rule (rule_name, rule_type, target_db, target_table, target_column, rule_params, severity) VALUES
('ods_user_info主键唯一性',     'pk_dup',               'ods_credit', 'ods_user_info',        'user_id',    '{"column": "user_id"}', 'CRITICAL'),
('ods_loan_apply主键唯一性',    'pk_dup',               'ods_credit', 'ods_loan_apply',       'apply_id',   '{"column": "apply_id"}', 'CRITICAL'),
('ods_repayment主键唯一性',     'pk_dup',               'ods_credit', 'ods_repayment',        'repay_id',   '{"column": "repay_id"}', 'CRITICAL'),
('ods_user_info手机号空值率',   'null_rate',            'ods_credit', 'ods_user_info',        'phone',      '{"column": "phone", "threshold": 0.05}', 'WARNING'),
('ods_loan_apply金额空值率',    'null_rate',            'ods_credit', 'ods_loan_apply',       'apply_amount','{"column": "apply_amount", "threshold": 0.01}', 'CRITICAL'),
('ods_user_info数据量波动',     'volume_fluctuation',   'ods_credit', 'ods_user_info',        NULL,         '{"fluctuation_threshold": 0.3}', 'WARNING'),
('ods_loan_apply数据量波动',    'volume_fluctuation',   'ods_credit', 'ods_loan_apply',       NULL,         '{"fluctuation_threshold": 0.3}', 'WARNING');

-- DWD层规则
INSERT INTO quality_rule (rule_name, rule_type, target_db, target_table, target_column, rule_params, severity) VALUES
('dwd_loan_detail主键唯一性',   'pk_dup',               'dwd_credit', 'dwd_loan_detail',      'apply_id',   '{"column": "apply_id"}', 'CRITICAL'),
('dwd_repay_detail金额一致性',  'custom_sql',           'dwd_credit', 'dwd_repay_detail',     NULL,         '{"sql": "SELECT COUNT(*) as cnt FROM dwd_credit.dwd_repay_detail WHERE repay_amount < 0", "operator": "eq", "expected": 0}', 'CRITICAL'),
('dwd_user_credit_profile空值', 'null_rate',            'dwd_credit', 'dwd_user_credit_profile','credit_score','{"column": "credit_score", "threshold": 0.10}', 'WARNING');

-- DWS层规则
INSERT INTO quality_rule (rule_name, rule_type, target_db, target_table, target_column, rule_params, severity) VALUES
('dws_user_loan_summary主键',   'pk_dup',               'dws_credit', 'dws_user_loan_summary','user_id',    '{"column": "user_id"}', 'CRITICAL'),
('dws_overdue_stats数据量波动', 'volume_fluctuation',   'dws_credit', 'dws_overdue_stats',    NULL,         '{"fluctuation_threshold": 0.5}', 'WARNING');

-- ADS层规则
INSERT INTO quality_rule (rule_name, rule_type, target_db, target_table, target_column, rule_params, severity) VALUES
('ads_first_loan_pass_rate范围','custom_sql',           'ads_credit', 'ads_risk_dashboard',   NULL,         '{"sql": "SELECT COUNT(*) as cnt FROM ads_credit.ads_risk_dashboard WHERE first_loan_pass_rate > 1 OR first_loan_pass_rate < 0", "operator": "eq", "expected": 0}', 'CRITICAL'),
('ads_overdue_rate_m1范围检查', 'custom_sql',           'ads_credit', 'ads_risk_dashboard',   NULL,         '{"sql": "SELECT COUNT(*) as cnt FROM ads_credit.ads_risk_dashboard WHERE overdue_rate_m1 > 1 OR overdue_rate_m1 < 0", "operator": "eq", "expected": 0}', 'WARNING');

-- 分区时效性规则
INSERT INTO quality_rule (rule_name, rule_type, target_db, target_table, target_column, rule_params, severity) VALUES
('ods_credit分区时效性',        'partition_timeliness',  'ods_credit', 'ods_loan_apply',       NULL,         '{"partition_col": "dt", "expected_delay_hours": 2}', 'WARNING'),
('dwd_credit分区时效性',        'partition_timeliness',  'dwd_credit', 'dwd_loan_detail',      NULL,         '{"partition_col": "dt", "expected_delay_hours": 4}', 'WARNING');
