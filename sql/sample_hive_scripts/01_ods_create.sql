-- ============================================================
-- ODS层: 从MySQL信贷业务库全量/增量同步到Hive ODS
-- 此文件记录ODS层建表与加载逻辑, 供血缘解析使用
-- ============================================================

-- 1. 用户信息表
CREATE TABLE IF NOT EXISTS ods_credit.ods_user_info (
    user_id         STRING  COMMENT '用户ID',
    user_name       STRING  COMMENT '用户姓名',
    id_card         STRING  COMMENT '身份证号',
    phone           STRING  COMMENT '手机号',
    gender          STRING  COMMENT '性别',
    age             INT     COMMENT '年龄',
    education       STRING  COMMENT '学历',
    marital_status  STRING  COMMENT '婚姻状况',
    province        STRING  COMMENT '省份',
    city            STRING  COMMENT '城市',
    register_time   STRING  COMMENT '注册时间',
    data_source     STRING  COMMENT '数据来源'
) COMMENT 'ODS-用户基本信息'
PARTITIONED BY (dt STRING)
STORED AS ORC;

-- 2. 贷款申请表
CREATE TABLE IF NOT EXISTS ods_credit.ods_loan_apply (
    apply_id        STRING  COMMENT '申请ID',
    user_id         STRING  COMMENT '用户ID',
    product_type    STRING  COMMENT '产品类型',
    apply_amount    DECIMAL(15,2) COMMENT '申请金额',
    apply_term      INT     COMMENT '申请期限(月)',
    apply_time      STRING  COMMENT '申请时间',
    channel         STRING  COMMENT '申请渠道'
) COMMENT 'ODS-贷款申请信息'
PARTITIONED BY (dt STRING)
STORED AS ORC;

-- 3. 审批结果表
CREATE TABLE IF NOT EXISTS ods_credit.ods_approval_result (
    approval_id     STRING  COMMENT '审批ID',
    apply_id        STRING  COMMENT '申请ID',
    user_id         STRING  COMMENT '用户ID',
    approval_status STRING  COMMENT '审批状态: approved/rejected/manual_review',
    approval_amount DECIMAL(15,2) COMMENT '审批金额',
    approval_term   INT     COMMENT '审批期限',
    interest_rate   DECIMAL(8,6) COMMENT '利率',
    risk_level      STRING  COMMENT '风险等级: A/B/C/D/E',
    approval_time   STRING  COMMENT '审批时间',
    reject_reason   STRING  COMMENT '拒绝原因'
) COMMENT 'ODS-审批结果'
PARTITIONED BY (dt STRING)
STORED AS ORC;

-- 4. 放款记录表
CREATE TABLE IF NOT EXISTS ods_credit.ods_loan_disbursement (
    disbursement_id STRING  COMMENT '放款ID',
    apply_id        STRING  COMMENT '申请ID',
    user_id         STRING  COMMENT '用户ID',
    loan_amount     DECIMAL(15,2) COMMENT '放款金额',
    loan_term       INT     COMMENT '放款期限',
    interest_rate   DECIMAL(8,6) COMMENT '利率',
    disbursement_time STRING COMMENT '放款时间',
    due_date        STRING  COMMENT '到期日'
) COMMENT 'ODS-放款记录'
PARTITIONED BY (dt STRING)
STORED AS ORC;

-- 5. 还款记录表
CREATE TABLE IF NOT EXISTS ods_credit.ods_repayment (
    repay_id        STRING  COMMENT '还款ID',
    disbursement_id STRING  COMMENT '放款ID',
    user_id         STRING  COMMENT '用户ID',
    period_no       INT     COMMENT '期数',
    due_amount      DECIMAL(15,2) COMMENT '应还金额',
    actual_amount   DECIMAL(15,2) COMMENT '实还金额',
    due_date        STRING  COMMENT '应还日期',
    actual_date     STRING  COMMENT '实还日期',
    repay_status    STRING  COMMENT '还款状态: normal/overdue/settled'
) COMMENT 'ODS-还款记录'
PARTITIONED BY (dt STRING)
STORED AS ORC;

-- 6. 征信信息表
CREATE TABLE IF NOT EXISTS ods_credit.ods_credit_report (
    report_id       STRING  COMMENT '报告ID',
    user_id         STRING  COMMENT '用户ID',
    credit_score    INT     COMMENT '信用评分',
    total_debt      DECIMAL(15,2) COMMENT '总负债',
    credit_card_count INT   COMMENT '信用卡数量',
    loan_count      INT     COMMENT '贷款笔数',
    overdue_count_6m INT    COMMENT '近6月逾期次数',
    query_count_3m  INT     COMMENT '近3月查询次数',
    report_time     STRING  COMMENT '报告时间'
) COMMENT 'ODS-征信报告'
PARTITIONED BY (dt STRING)
STORED AS ORC;
