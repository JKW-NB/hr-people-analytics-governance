-- ============================================================================
-- 项目：企业人力资源数据治理与组织效能运营 (People Analytics & Data Governance)
-- 脚本：01_build_governance_datamart.sql (DuckDB SQL)
-- 分层：ODS 原始层 -> DQC 质量检核层 -> MDM/DWD 治理清洗与隔离层 -> SEC 脱敏视图层 -> DWS/DM 业务运营集市层
-- 说明：脚本中 {{RAW_DIR}} 占位符由 Python 驱动脚本自动替换为相对路径解析后的绝对路径
-- ============================================================================

-- ----------------------------------------------------------------------------
-- 1. ODS 原始接入层（保留各源系统原始脏数据，用于治理前后对比）
-- ----------------------------------------------------------------------------
CREATE OR REPLACE TABLE ods_hr_roster AS
SELECT * FROM read_csv_auto(
    '{{RAW_DIR}}/raw_hr_roster.csv',
    header=true,
    types={'Attrition': 'VARCHAR', 'OverTime': 'VARCHAR', 'Phone': 'VARCHAR', 'IDCard_Mock': 'VARCHAR'}
);

CREATE OR REPLACE TABLE ods_org_headcount AS
SELECT * FROM read_csv_auto('{{RAW_DIR}}/raw_org_headcount.csv', header=true);

CREATE OR REPLACE TABLE ods_recruitment_cost AS
SELECT * FROM read_csv_auto('{{RAW_DIR}}/raw_recruitment_cost.csv', header=true);

CREATE OR REPLACE TABLE ods_attendance_monthly AS
SELECT * FROM read_csv_auto('{{RAW_DIR}}/raw_attendance_monthly.csv', header=true);

-- ----------------------------------------------------------------------------
-- 2. MDM 组织架构主数据映射表（解决部门历史别名、大小写与空格不统一）
-- ----------------------------------------------------------------------------
CREATE OR REPLACE TABLE dim_org_department AS
SELECT
    DeptCode AS dept_code,
    StdDeptName AS std_dept_name,
    DeptNameCN AS dept_name_cn,
    BudgetHC AS budget_hc,
    AnnualRevenueContribution_Wan AS annual_revenue_wan,
    DeptHead AS dept_head
FROM ods_org_headcount;

CREATE OR REPLACE TABLE dim_org_dept_alias_map AS
WITH split_legacy AS (
    SELECT
        DeptCode AS dept_code,
        StdDeptName AS std_dept_name,
        DeptNameCN AS dept_name_cn,
        UNNEST(string_split(LegacyNames, '|')) AS alias_name
    FROM ods_org_headcount
)
SELECT DeptCode AS dept_code, StdDeptName AS std_dept_name, DeptNameCN AS dept_name_cn, TRIM(LOWER(StdDeptName)) AS match_key FROM ods_org_headcount
UNION
SELECT DeptCode AS dept_code, StdDeptName AS std_dept_name, DeptNameCN AS dept_name_cn, TRIM(LOWER(DeptNameCN)) AS match_key FROM ods_org_headcount
UNION
SELECT dept_code, std_dept_name, dept_name_cn, TRIM(LOWER(alias_name)) AS match_key FROM split_legacy;

-- ----------------------------------------------------------------------------
-- 3. DQC 自动化数据质量检核层（5 维度 10 条规则，含 P0/P1/P2 分级与 SLA）
-- ----------------------------------------------------------------------------
CREATE OR REPLACE TABLE dqc_rule_results AS
-- DQ-01: 唯一性 - 花名册主键重复
SELECT
    'DQ-01' AS rule_id,
    '唯一性' AS dimension,
    'P0' AS severity,
    2 AS sla_hours,
    'ods_hr_roster' AS table_name,
    '员工工号(EmployeeNumber)存在重复记录' AS rule_desc,
    'HRIS系统管理员' AS data_owner,
    COUNT(*) AS checked_rows,
    COUNT(*) - COUNT(DISTINCT EmployeeNumber) AS failed_rows,
    ROUND(100.0 * COUNT(DISTINCT EmployeeNumber) / NULLIF(COUNT(*), 0), 2) AS pass_rate
FROM ods_hr_roster

UNION ALL
-- DQ-02: 一致性(主数据) - 部门名称不符合标准主数据字典
SELECT
    'DQ-02', '一致性(主数据)', 'P1', 24, 'ods_hr_roster',
    '部门名称未命中标准组织主数据(存在历史别名/大小写/空格)',
    '组织发展COE',
    COUNT(*),
    SUM(CASE WHEN Department NOT IN (SELECT std_dept_name FROM dim_org_department) THEN 1 ELSE 0 END),
    ROUND(100.0 * SUM(CASE WHEN Department IN (SELECT std_dept_name FROM dim_org_department) THEN 1 ELSE 0 END) / NULLIF(COUNT(*), 0), 2)
FROM ods_hr_roster

UNION ALL
-- DQ-03: 完整性 - 月薪字段缺失
SELECT
    'DQ-03', '完整性', 'P1', 24, 'ods_hr_roster',
    '员工月薪(MonthlyIncome)为空值',
    '薪酬绩效团队',
    COUNT(*),
    SUM(CASE WHEN MonthlyIncome IS NULL THEN 1 ELSE 0 END),
    ROUND(100.0 * SUM(CASE WHEN MonthlyIncome IS NOT NULL THEN 1 ELSE 0 END) / NULLIF(COUNT(*), 0), 2)
FROM ods_hr_roster

UNION ALL
-- DQ-04: 完整性 - 直属主管ID缺失
SELECT
    'DQ-04', '完整性', 'P2', 72, 'ods_hr_roster',
    '直属主管ID(ManagerID)为空值，影响汇报链权限控制',
    'HRBP团队',
    COUNT(*),
    SUM(CASE WHEN ManagerID IS NULL THEN 1 ELSE 0 END),
    ROUND(100.0 * SUM(CASE WHEN ManagerID IS NOT NULL THEN 1 ELSE 0 END) / NULLIF(COUNT(*), 0), 2)
FROM ods_hr_roster

UNION ALL
-- DQ-05: 准确性 - 离职日期早于入职日期
SELECT
    'DQ-05', '准确性', 'P0', 2, 'ods_hr_roster',
    '离职日期(LeaveDate)早于入职日期(HireDate)',
    '员工关系团队',
    COUNT(*),
    SUM(CASE WHEN LeaveDate IS NOT NULL AND TRY_CAST(LeaveDate AS DATE) < TRY_CAST(HireDate AS DATE) THEN 1 ELSE 0 END),
    ROUND(100.0 * SUM(CASE WHEN NOT (LeaveDate IS NOT NULL AND TRY_CAST(LeaveDate AS DATE) < TRY_CAST(HireDate AS DATE)) THEN 1 ELSE 0 END) / NULLIF(COUNT(*), 0), 2)
FROM ods_hr_roster

UNION ALL
-- DQ-06: 准确性 - 月薪 <= 0
SELECT
    'DQ-06', '准确性', 'P0', 2, 'ods_hr_roster',
    '员工月薪(MonthlyIncome)小于等于0，存在算薪错误风险',
    '薪酬绩效团队',
    COUNT(*),
    SUM(CASE WHEN MonthlyIncome IS NOT NULL AND MonthlyIncome <= 0 THEN 1 ELSE 0 END),
    ROUND(100.0 * SUM(CASE WHEN NOT (MonthlyIncome IS NOT NULL AND MonthlyIncome <= 0) THEN 1 ELSE 0 END) / NULLIF(COUNT(*), 0), 2)
FROM ods_hr_roster

UNION ALL
-- DQ-07: 一致性(外键) - 招聘表孤儿工号
SELECT
    'DQ-07', '一致性(外键)', 'P1', 24, 'ods_recruitment_cost',
    'ATS招聘记录工号在HRIS员工花名册中不存在(孤儿记录)',
    '招聘运营团队',
    COUNT(*),
    SUM(CASE WHEN EmployeeNumber NOT IN (SELECT DISTINCT EmployeeNumber FROM ods_hr_roster) THEN 1 ELSE 0 END),
    ROUND(100.0 * SUM(CASE WHEN EmployeeNumber IN (SELECT DISTINCT EmployeeNumber FROM ods_hr_roster) THEN 1 ELSE 0 END) / NULLIF(COUNT(*), 0), 2)
FROM ods_recruitment_cost

UNION ALL
-- DQ-08: 跨系统一致性 - 幽灵员工考勤风险
SELECT
    'DQ-08', '跨系统一致性', 'P0', 2, 'ods_attendance_monthly',
    'HRIS已离职员工仍出现在2026-11月OA考勤表中(幽灵员工/多发薪资风险)',
    '薪酬与考勤团队',
    COUNT(*),
    SUM(CASE WHEN EmployeeNumber IN (SELECT DISTINCT EmployeeNumber FROM ods_hr_roster WHERE Attrition = 'Yes') THEN 1 ELSE 0 END),
    ROUND(100.0 * SUM(CASE WHEN EmployeeNumber NOT IN (SELECT DISTINCT EmployeeNumber FROM ods_hr_roster WHERE Attrition = 'Yes') THEN 1 ELSE 0 END) / NULLIF(COUNT(*), 0), 2)
FROM ods_attendance_monthly

UNION ALL
-- DQ-09: 准确性 - 加班工时超出物理合理范围
SELECT
    'DQ-09', '准确性', 'P1', 24, 'ods_attendance_monthly',
    '月加班工时(OvertimeHours)为负数或超过300小时物理上限',
    '考勤系统管理员',
    COUNT(*),
    SUM(CASE WHEN OvertimeHours < 0 OR OvertimeHours > 300 THEN 1 ELSE 0 END),
    ROUND(100.0 * SUM(CASE WHEN OvertimeHours >= 0 AND OvertimeHours <= 300 THEN 1 ELSE 0 END) / NULLIF(COUNT(*), 0), 2)
FROM ods_attendance_monthly

UNION ALL
-- DQ-10: 完整性 - 招聘成本缺失
SELECT
    'DQ-10', '完整性', 'P2', 72, 'ods_recruitment_cost',
    '招聘单人成本(RecruitCost_CNY)为空值',
    '招聘运营团队',
    COUNT(*),
    SUM(CASE WHEN RecruitCost_CNY IS NULL THEN 1 ELSE 0 END),
    ROUND(100.0 * SUM(CASE WHEN RecruitCost_CNY IS NOT NULL THEN 1 ELSE 0 END) / NULLIF(COUNT(*), 0), 2)
FROM ods_recruitment_cost;

-- ----------------------------------------------------------------------------
-- 4. 异常数据隔离表 (Quarantine Tables - 供业务部门工单认领核查)
-- ----------------------------------------------------------------------------
CREATE OR REPLACE TABLE quarantine_ghost_attendance AS
SELECT
    a.EmployeeNumber,
    a.StatMonth,
    a.WorkDays,
    a.OvertimeHours,
    r.EmploymentStatus,
    r.LeaveDate,
    'P0-已离职员工仍存在当月考勤打卡，需立即冻结薪资核算并核查OA账号注销状态' AS issue_action
FROM ods_attendance_monthly a
JOIN (
    SELECT DISTINCT EmployeeNumber, EmploymentStatus, LeaveDate, Attrition
    FROM ods_hr_roster
) r ON a.EmployeeNumber = r.EmployeeNumber
WHERE r.Attrition = 'Yes';

CREATE OR REPLACE TABLE quarantine_recruitment_orphans AS
SELECT
    rc.*,
    'P1-ATS系统工号在HRIS花名册中无对应记录，疑似爽约未入职或工号同步失败' AS issue_action
FROM ods_recruitment_cost rc
WHERE rc.EmployeeNumber NOT IN (SELECT DISTINCT EmployeeNumber FROM ods_hr_roster);

-- ----------------------------------------------------------------------------
-- 5. DWD 治理清洗层（主数据映射、去重、异常置空打标、不盲目捏造数值）
-- ----------------------------------------------------------------------------
CREATE OR REPLACE TABLE dwd_hr_roster_clean AS
WITH dedup AS (
    SELECT
        *,
        ROW_NUMBER() OVER (PARTITION BY EmployeeNumber ORDER BY HireDate ASC) AS rn
    FROM ods_hr_roster
),
mapped AS (
    SELECT
        d.EmployeeNumber AS employee_id,
        d.Age AS age,
        d.Gender AS gender,
        d.EducationField AS education_field,
        d.MaritalStatus AS marital_status,
        COALESCE(m.dept_code, 'DEPT_UNKNOWN') AS dept_code,
        COALESCE(m.std_dept_name, d.Department) AS std_dept_name,
        COALESCE(m.dept_name_cn, d.Department) AS dept_name_cn,
        CASE WHEN d.Department != COALESCE(m.std_dept_name, d.Department) THEN 1 ELSE 0 END AS dq_dept_standardized_flag,
        d.JobRole AS job_role,
        d.JobLevel AS job_level,
        d.BusinessTravel AS business_travel,
        d.DistanceFromHome AS distance_from_home,
        CASE WHEN d.MonthlyIncome IS NOT NULL AND d.MonthlyIncome > 0 THEN d.MonthlyIncome ELSE NULL END AS monthly_income_valid,
        CASE WHEN d.MonthlyIncome IS NULL OR d.MonthlyIncome <= 0 THEN 1 ELSE 0 END AS dq_income_anomaly_flag,
        d.PercentSalaryHike AS percent_salary_hike,
        d.StockOptionLevel AS stock_option_level,
        d.TotalWorkingYears AS total_working_years,
        d.YearsAtCompany AS years_at_company,
        d.YearsInCurrentRole AS years_in_current_role,
        d.YearsSinceLastPromotion AS years_since_last_promotion,
        d.YearsWithCurrManager AS years_with_curr_manager,
        d.PerformanceRating AS performance_rating,
        d.JobSatisfaction AS job_satisfaction,
        d.EnvironmentSatisfaction AS environment_satisfaction,
        d.WorkLifeBalance AS work_life_balance,
        d.OverTime AS overtime_flag,
        d.Attrition AS attrition_flag,
        TRY_CAST(d.HireDate AS DATE) AS hire_date,
        CASE
            WHEN d.LeaveDate IS NOT NULL AND TRY_CAST(d.LeaveDate AS DATE) < TRY_CAST(d.HireDate AS DATE) THEN NULL
            ELSE TRY_CAST(d.LeaveDate AS DATE)
        END AS leave_date_valid,
        CASE
            WHEN d.LeaveDate IS NOT NULL AND TRY_CAST(d.LeaveDate AS DATE) < TRY_CAST(d.HireDate AS DATE) THEN 1
            ELSE 0
        END AS dq_date_anomaly_flag,
        d.EmploymentStatus AS employment_status,
        d.ManagerID AS manager_id,
        d.Phone AS phone_raw,
        d.IDCard_Mock AS idcard_raw
    FROM dedup d
    LEFT JOIN dim_org_dept_alias_map m
        ON TRIM(LOWER(d.Department)) = m.match_key
    WHERE d.rn = 1
)
SELECT * FROM mapped;

CREATE OR REPLACE TABLE dwd_recruitment_clean AS
SELECT
    rc.EmployeeNumber AS employee_id,
    rc.Channel AS channel,
    rc.RecruitCost_CNY AS recruit_cost_cny,
    rc.TimeToFillDays AS time_to_fill_days,
    rc.ProbationPassed AS probation_passed
FROM ods_recruitment_cost rc
INNER JOIN dwd_hr_roster_clean r
    ON rc.EmployeeNumber = r.employee_id;

CREATE OR REPLACE TABLE dwd_attendance_clean AS
SELECT
    a.EmployeeNumber AS employee_id,
    a.StatMonth AS stat_month,
    a.WorkDays AS work_days,
    a.LateCount AS late_count,
    a.AbsentDays AS absent_days,
    CASE
        WHEN a.OvertimeHours < 0 OR a.OvertimeHours > 300 THEN NULL
        ELSE a.OvertimeHours
    END AS overtime_hours_valid,
    CASE WHEN a.OvertimeHours < 0 OR a.OvertimeHours > 300 THEN 1 ELSE 0 END AS dq_ot_anomaly_flag
FROM ods_attendance_monthly a
INNER JOIN dwd_hr_roster_clean r
    ON a.EmployeeNumber = r.employee_id
WHERE r.attrition_flag = 'No'; -- 剔除幽灵员工，仅保留在职/试用期有效考勤

-- ----------------------------------------------------------------------------
-- 6. SEC 数据安全分级脱敏视图层（面向业务主管/非薪酬角色，L3/L4 脱敏）
-- ----------------------------------------------------------------------------
CREATE OR REPLACE VIEW sec_view_hr_business_manager AS
WITH income_band AS (
    SELECT
        employee_id,
        NTILE(4) OVER (PARTITION BY job_level ORDER BY monthly_income_valid) AS income_quartile
    FROM dwd_hr_roster_clean
    WHERE monthly_income_valid IS NOT NULL
)
SELECT
    r.employee_id,
    r.dept_code,
    r.dept_name_cn,
    r.job_role,
    r.job_level,
    r.employment_status,
    r.years_at_company,
    r.overtime_flag,
    r.performance_rating,
    -- L4 机密字段：手机号中间 4 位掩码脱敏
    CONCAT(SUBSTR(CAST(r.phone_raw AS VARCHAR), 1, 3), '****', SUBSTR(CAST(r.phone_raw AS VARCHAR), 8, 4)) AS phone_masked,
    -- L4 机密字段：身份证号中间 10 位掩码脱敏
    CONCAT(SUBSTR(CAST(r.idcard_raw AS VARCHAR), 1, 6), '********', SUBSTR(CAST(r.idcard_raw AS VARCHAR), 15, 4)) AS idcard_masked,
    -- L4 机密字段：月薪泛化为同职级分位区间，不暴露明文金额
    CASE ib.income_quartile
        WHEN 1 THEN 'P0-P25 (同职级低位)'
        WHEN 2 THEN 'P25-P50 (同职级中低位)'
        WHEN 3 THEN 'P50-P75 (同职级中高位)'
        WHEN 4 THEN 'P75-P100 (同职级高位)'
        ELSE '待补全'
    END AS salary_level_band
FROM dwd_hr_roster_clean r
LEFT JOIN income_band ib ON r.employee_id = ib.employee_id;

-- ----------------------------------------------------------------------------
-- 7. DWS 业务运营宽表与主题集市层
-- ----------------------------------------------------------------------------
CREATE OR REPLACE TABLE dws_hr_employee_wide AS
WITH level_median AS (
    SELECT
        job_level,
        MEDIAN(monthly_income_valid) AS level_median_income
    FROM dwd_hr_roster_clean
    WHERE monthly_income_valid IS NOT NULL
    GROUP BY job_level
)
SELECT
    r.*,
    o.budget_hc,
    o.annual_revenue_wan,
    o.dept_head,
    rc.channel,
    rc.recruit_cost_cny,
    rc.time_to_fill_days,
    rc.probation_passed,
    a.work_days,
    a.late_count,
    a.absent_days,
    a.overtime_hours_valid,
    lm.level_median_income,
    -- 相对同职级中位薪资比率（< 1.0 表示低于同职级中位值）
    ROUND(r.monthly_income_valid / NULLIF(lm.level_median_income, 0), 3) AS compa_ratio,
    -- 司龄分层（用于生命周期分析）
    CASE
        WHEN r.years_at_company <= 1 THEN '0-1年(融入期)'
        WHEN r.years_at_company <= 3 THEN '1-3年(成长期)'
        WHEN r.years_at_company <= 5 THEN '3-5年(成熟期)'
        ELSE '5年以上(资深期)'
    END AS tenure_band,
    -- 是否高绩效（IBM 数据集中 PerformanceRating 仅有 3 和 4，4 为卓越高绩效）
    CASE WHEN r.performance_rating = 4 THEN 1 ELSE 0 END AS is_high_performer,
    -- 业务可解释的流失高危预警规则（加班 + 薪资低于同职级中位或长期未晋升 + 低满意度/低股票激励）
    CASE
        WHEN r.overtime_flag = 'Yes'
         AND (r.stock_option_level = 0 OR r.job_satisfaction <= 2 OR r.monthly_income_valid < lm.level_median_income)
        THEN '高危(P0干预)'
        WHEN r.overtime_flag = 'Yes' OR (r.years_since_last_promotion >= 3 AND r.job_satisfaction <= 2)
        THEN '中危(P1关注)'
        ELSE '稳定'
    END AS risk_tier
FROM dwd_hr_roster_clean r
LEFT JOIN dim_org_department o ON r.dept_code = o.dept_code
LEFT JOIN dwd_recruitment_clean rc ON r.employee_id = rc.employee_id
LEFT JOIN dwd_attendance_clean a ON r.employee_id = a.employee_id
LEFT JOIN level_median lm ON r.job_level = lm.job_level;

-- 主题集市 1：部门级组织健康度与人效汇总
CREATE OR REPLACE TABLE dm_dept_org_health AS
SELECT
    dept_code,
    dept_name_cn,
    std_dept_name,
    MAX(budget_hc) AS budget_hc,
    COUNT(*) AS total_headcount_hist,
    SUM(CASE WHEN attrition_flag = 'No' THEN 1 ELSE 0 END) AS active_headcount,
    SUM(CASE WHEN employment_status = '试用期' THEN 1 ELSE 0 END) AS probation_headcount,
    SUM(CASE WHEN attrition_flag = 'Yes' THEN 1 ELSE 0 END) AS attrition_count,
    ROUND(100.0 * SUM(CASE WHEN attrition_flag = 'No' THEN 1 ELSE 0 END) / NULLIF(MAX(budget_hc), 0), 2) AS hc_utilization_pct,
    ROUND(100.0 * SUM(CASE WHEN attrition_flag = 'Yes' THEN 1 ELSE 0 END) / NULLIF(COUNT(*), 0), 2) AS attrition_rate_pct,
    ROUND(100.0 * SUM(CASE WHEN overtime_flag = 'Yes' THEN 1 ELSE 0 END) / NULLIF(COUNT(*), 0), 2) AS overtime_pct,
    ROUND(AVG(monthly_income_valid), 0) AS avg_monthly_income,
    ROUND(MAX(annual_revenue_wan) * 1.0 / NULLIF(SUM(CASE WHEN attrition_flag = 'No' THEN 1 ELSE 0 END), 0), 2) AS revenue_per_active_hc_wan,
    ROUND(100.0 * SUM(CASE WHEN is_high_performer = 1 AND attrition_flag = 'No' THEN 1 ELSE 0 END)
        / NULLIF(SUM(CASE WHEN is_high_performer = 1 THEN 1 ELSE 0 END), 0), 2) AS high_perf_retention_pct
FROM dws_hr_employee_wide
GROUP BY dept_code, dept_name_cn, std_dept_name;

-- 主题集市 2：招聘渠道质量与 ROI 汇总
CREATE OR REPLACE TABLE dm_channel_roi AS
SELECT
    channel,
    COUNT(*) AS hired_count,
    SUM(CASE WHEN attrition_flag = 'No' THEN 1 ELSE 0 END) AS retained_count,
    ROUND(100.0 * SUM(CASE WHEN attrition_flag = 'No' THEN 1 ELSE 0 END) / NULLIF(COUNT(*), 0), 2) AS retention_rate_pct,
    ROUND(100.0 * SUM(CASE WHEN probation_passed = '通过' THEN 1 ELSE 0 END) / NULLIF(COUNT(*), 0), 2) AS probation_pass_rate_pct,
    ROUND(100.0 * SUM(CASE WHEN is_high_performer = 1 THEN 1 ELSE 0 END) / NULLIF(COUNT(*), 0), 2) AS high_perf_rate_pct,
    ROUND(AVG(recruit_cost_cny), 0) AS avg_cost_per_hire_cny,
    ROUND(AVG(time_to_fill_days), 1) AS avg_time_to_fill_days,
    ROUND(SUM(COALESCE(recruit_cost_cny, 0)), 0) AS total_channel_spend_cny,
    -- 核心 ROI 指标：单名“有效留存且通过试用期”员工的真实获取成本
    ROUND(
        SUM(COALESCE(recruit_cost_cny, 0)) / NULLIF(SUM(CASE WHEN attrition_flag = 'No' AND probation_passed = '通过' THEN 1 ELSE 0 END), 0),
        0
    ) AS effective_retained_cost_cny
FROM dws_hr_employee_wide
WHERE channel IS NOT NULL
GROUP BY channel
ORDER BY effective_retained_cost_cny ASC;
