-- ============================================================
-- DWS层: 汇总数据
-- ============================================================

-- 1. 用户维度贷款汇总
INSERT OVERWRITE TABLE dws_credit.dws_user_loan_summary PARTITION (dt = '${bizdate}')
SELECT
    ld.user_id,
    ld.user_name,
    ld.province,
    ld.city,
    COUNT(DISTINCT ld.apply_id)                         AS total_apply_cnt,
    SUM(ld.is_approved)                                 AS approved_cnt,
    SUM(ld.is_disbursed)                                AS disbursed_cnt,
    SUM(ld.apply_amount)                                AS total_apply_amount,
    SUM(CASE WHEN ld.is_disbursed = 1 THEN ld.loan_amount ELSE 0 END) AS total_loan_amount,
    AVG(ld.apply_to_approval_days)                      AS avg_approval_days,
    CASE WHEN COUNT(DISTINCT ld.apply_id) > 0
         THEN SUM(ld.is_approved) / COUNT(DISTINCT ld.apply_id)
         ELSE 0 END                                     AS approval_rate,
    cp.credit_score,
    cp.credit_grade,
    cp.risk_tag
FROM dwd_credit.dwd_loan_detail ld
LEFT JOIN dwd_credit.dwd_user_credit_profile cp
    ON ld.user_id = cp.user_id AND cp.dt = '${bizdate}'
WHERE ld.dt = '${bizdate}'
GROUP BY ld.user_id, ld.user_name, ld.province, ld.city,
         cp.credit_score, cp.credit_grade, cp.risk_tag;


-- 2. 逾期统计汇总
INSERT OVERWRITE TABLE dws_credit.dws_overdue_stats PARTITION (dt = '${bizdate}')
SELECT
    rd.user_id,
    COUNT(CASE WHEN rd.is_overdue = 1 AND rd.overdue_days BETWEEN 1 AND 30 THEN 1 END)  AS m1_overdue_cnt,
    COUNT(CASE WHEN rd.is_overdue = 1 AND rd.overdue_days BETWEEN 31 AND 60 THEN 1 END) AS m2_overdue_cnt,
    COUNT(CASE WHEN rd.is_overdue = 1 AND rd.overdue_days > 60 THEN 1 END)              AS m3_plus_overdue_cnt,
    SUM(CASE WHEN rd.is_overdue = 1 THEN rd.shortage_amount ELSE 0 END)                 AS total_overdue_amount,
    COUNT(DISTINCT rd.disbursement_id)                                                    AS total_loan_cnt,
    SUM(rd.due_amount)                                                                    AS total_due_amount,
    SUM(rd.actual_amount)                                                                 AS total_repaid_amount
FROM dwd_credit.dwd_repay_detail rd
WHERE rd.dt = '${bizdate}'
GROUP BY rd.user_id;


-- 3. 渠道维度申请汇总
INSERT OVERWRITE TABLE dws_credit.dws_channel_summary PARTITION (dt = '${bizdate}')
SELECT
    ld.channel,
    ld.product_type,
    COUNT(DISTINCT ld.apply_id)       AS apply_cnt,
    SUM(ld.is_approved)               AS approved_cnt,
    SUM(ld.is_disbursed)              AS disbursed_cnt,
    SUM(ld.apply_amount)              AS total_apply_amount,
    SUM(CASE WHEN ld.is_disbursed = 1 THEN ld.loan_amount ELSE 0 END) AS total_loan_amount,
    CASE WHEN COUNT(DISTINCT ld.apply_id) > 0
         THEN SUM(ld.is_approved) / COUNT(DISTINCT ld.apply_id)
         ELSE 0 END                   AS approval_rate,
    CASE WHEN SUM(ld.is_approved) > 0
         THEN SUM(ld.is_disbursed) / SUM(ld.is_approved)
         ELSE 0 END                   AS disburse_convert_rate
FROM dwd_credit.dwd_loan_detail ld
WHERE ld.dt = '${bizdate}'
GROUP BY ld.channel, ld.product_type;
