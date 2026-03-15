-- ============================================================
-- DWD层: 明细数据清洗与维度关联
-- ============================================================

-- 1. 贷款全流程明细宽表
INSERT OVERWRITE TABLE dwd_credit.dwd_loan_detail PARTITION (dt = '${bizdate}')
SELECT
    a.apply_id,
    a.user_id,
    u.user_name,
    u.age,
    u.education,
    u.province,
    u.city,
    a.product_type,
    a.apply_amount,
    a.apply_term,
    a.apply_time,
    a.channel,
    ar.approval_id,
    ar.approval_status,
    ar.approval_amount,
    ar.approval_term,
    ar.interest_rate AS approval_rate,
    ar.risk_level,
    ar.approval_time,
    ar.reject_reason,
    d.disbursement_id,
    d.loan_amount,
    d.loan_term,
    d.interest_rate AS loan_rate,
    d.disbursement_time,
    d.due_date,
    -- 衍生字段
    DATEDIFF(ar.approval_time, a.apply_time) AS apply_to_approval_days,
    CASE WHEN ar.approval_status = 'approved' THEN 1 ELSE 0 END AS is_approved,
    CASE WHEN d.disbursement_id IS NOT NULL THEN 1 ELSE 0 END AS is_disbursed
FROM ods_credit.ods_loan_apply a
LEFT JOIN ods_credit.ods_user_info u
    ON a.user_id = u.user_id AND u.dt = '${bizdate}'
LEFT JOIN ods_credit.ods_approval_result ar
    ON a.apply_id = ar.apply_id AND ar.dt = '${bizdate}'
LEFT JOIN ods_credit.ods_loan_disbursement d
    ON a.apply_id = d.apply_id AND d.dt = '${bizdate}'
WHERE a.dt = '${bizdate}';


-- 2. 还款明细宽表
INSERT OVERWRITE TABLE dwd_credit.dwd_repay_detail PARTITION (dt = '${bizdate}')
SELECT
    r.repay_id,
    r.disbursement_id,
    r.user_id,
    u.user_name,
    r.period_no,
    r.due_amount,
    r.actual_amount,
    r.due_date,
    r.actual_date,
    r.repay_status,
    d.loan_amount,
    d.loan_term,
    d.interest_rate,
    d.disbursement_time,
    -- 衍生字段
    CASE WHEN r.repay_status = 'overdue' THEN 1 ELSE 0 END AS is_overdue,
    DATEDIFF(r.actual_date, r.due_date) AS overdue_days,
    r.due_amount - r.actual_amount AS shortage_amount
FROM ods_credit.ods_repayment r
LEFT JOIN ods_credit.ods_loan_disbursement d
    ON r.disbursement_id = d.disbursement_id AND d.dt = '${bizdate}'
LEFT JOIN ods_credit.ods_user_info u
    ON r.user_id = u.user_id AND u.dt = '${bizdate}'
WHERE r.dt = '${bizdate}';


-- 3. 用户信用画像宽表(关联征信维表)
INSERT OVERWRITE TABLE dwd_credit.dwd_user_credit_profile PARTITION (dt = '${bizdate}')
SELECT
    u.user_id,
    u.user_name,
    u.age,
    u.gender,
    u.education,
    u.marital_status,
    u.province,
    u.city,
    u.register_time,
    cr.credit_score,
    cr.total_debt,
    cr.credit_card_count,
    cr.loan_count,
    cr.overdue_count_6m,
    cr.query_count_3m,
    cr.report_time,
    -- 信用等级衍生
    CASE
        WHEN cr.credit_score >= 700 THEN 'excellent'
        WHEN cr.credit_score >= 600 THEN 'good'
        WHEN cr.credit_score >= 500 THEN 'fair'
        ELSE 'poor'
    END AS credit_grade,
    CASE
        WHEN cr.overdue_count_6m = 0 AND cr.credit_score >= 650 THEN 'low'
        WHEN cr.overdue_count_6m <= 2 AND cr.credit_score >= 500 THEN 'medium'
        ELSE 'high'
    END AS risk_tag
FROM ods_credit.ods_user_info u
LEFT JOIN ods_credit.ods_credit_report cr
    ON u.user_id = cr.user_id AND cr.dt = '${bizdate}'
WHERE u.dt = '${bizdate}';
