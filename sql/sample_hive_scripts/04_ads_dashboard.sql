-- ============================================================
-- ADS层: 应用数据服务 - 风控看板指标
-- ============================================================

-- 1. 风控综合看板
INSERT OVERWRITE TABLE ads_credit.ads_risk_dashboard PARTITION (dt = '${bizdate}')
SELECT
    '${bizdate}' AS stat_date,
    -- 首贷通过率
    SUM(CASE WHEN uls.total_apply_cnt = 1 AND uls.approved_cnt > 0 THEN 1 ELSE 0 END)
        / NULLIF(SUM(CASE WHEN uls.total_apply_cnt = 1 THEN 1 ELSE 0 END), 0)
        AS first_loan_pass_rate,
    -- 整体审批通过率
    SUM(uls.approved_cnt) / NULLIF(SUM(uls.total_apply_cnt), 0)
        AS overall_approval_rate,
    -- 审批→放款转化率
    SUM(uls.disbursed_cnt) / NULLIF(SUM(uls.approved_cnt), 0)
        AS approval_to_disburse_rate,
    -- M1逾期率
    SUM(os.m1_overdue_cnt) / NULLIF(SUM(os.total_loan_cnt), 0)
        AS overdue_rate_m1,
    -- M2逾期率
    SUM(os.m2_overdue_cnt) / NULLIF(SUM(os.total_loan_cnt), 0)
        AS overdue_rate_m2,
    -- M3+逾期率
    SUM(os.m3_plus_overdue_cnt) / NULLIF(SUM(os.total_loan_cnt), 0)
        AS overdue_rate_m3_plus,
    -- 总放款金额
    SUM(uls.total_loan_amount) AS total_loan_amount,
    -- 总逾期金额
    SUM(os.total_overdue_amount) AS total_overdue_amount,
    -- 用户数
    COUNT(DISTINCT uls.user_id) AS total_user_cnt
FROM dws_credit.dws_user_loan_summary uls
LEFT JOIN dws_credit.dws_overdue_stats os
    ON uls.user_id = os.user_id AND os.dt = '${bizdate}'
WHERE uls.dt = '${bizdate}';


-- 2. 风险等级分布看板
INSERT OVERWRITE TABLE ads_credit.ads_risk_distribution PARTITION (dt = '${bizdate}')
SELECT
    '${bizdate}' AS stat_date,
    uls.credit_grade,
    uls.risk_tag,
    COUNT(DISTINCT uls.user_id) AS user_cnt,
    SUM(uls.total_loan_amount) AS loan_amount,
    AVG(uls.credit_score) AS avg_credit_score,
    SUM(uls.approved_cnt) / NULLIF(SUM(uls.total_apply_cnt), 0) AS approval_rate
FROM dws_credit.dws_user_loan_summary uls
WHERE uls.dt = '${bizdate}'
GROUP BY uls.credit_grade, uls.risk_tag;


-- 3. 渠道转化漏斗看板
INSERT OVERWRITE TABLE ads_credit.ads_channel_funnel PARTITION (dt = '${bizdate}')
SELECT
    '${bizdate}' AS stat_date,
    cs.channel,
    cs.product_type,
    cs.apply_cnt,
    cs.approved_cnt,
    cs.disbursed_cnt,
    cs.total_apply_amount,
    cs.total_loan_amount,
    cs.approval_rate,
    cs.disburse_convert_rate
FROM dws_credit.dws_channel_summary cs
WHERE cs.dt = '${bizdate}';
