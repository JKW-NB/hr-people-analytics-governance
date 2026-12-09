"""
Step 1: 执行 DuckDB SQL 数据治理与业务集市建模，输出 5 维数据质量评估报告与 HR 运营深度分析
所有核心指标均持久化至 data/processed/verified_metrics_summary.json，确保后续图表与报告口径 100% 一致。
"""

import json
from pathlib import Path
import duckdb
import numpy as np
import pandas as pd
from scipy import stats

PROJECT_ROOT = Path(__file__).resolve().parent.parent
RAW_DIR = PROJECT_ROOT / "data" / "raw"
PROC_DIR = PROJECT_ROOT / "data" / "processed"
SQL_PATH = PROJECT_ROOT / "sql" / "01_build_governance_datamart.sql"
DB_PATH = PROC_DIR / "hr_governance.duckdb"
PROC_DIR.mkdir(parents=True, exist_ok=True)


def run_sql_pipeline(con: duckdb.DuckDBPyConnection):
    sql_text = SQL_PATH.read_text(encoding="utf-8")
    raw_dir_posix = RAW_DIR.resolve().as_posix()
    sql_rendered = sql_text.replace("{{RAW_DIR}}", raw_dir_posix)
    con.execute(sql_rendered)
    print("[OK] DuckDB SQL 治理与业务集市脚本执行完成。")


def compute_dq_scores(con: duckdb.DuckDBPyConnection):
    dqc_df = con.execute("SELECT * FROM dqc_rule_results ORDER BY rule_id").df()
    weight_map = {"P0": 3, "P1": 2, "P2": 1}
    dqc_df["weight"] = dqc_df["severity"].map(weight_map)

    # 治理前加权健康分
    score_before = float(
        np.average(dqc_df["pass_rate"], weights=dqc_df["weight"])
    )

    # 校验治理后各规则通过率（完整率缺失项保留为待业务补录工单，绝不捏造真实薪资/主管ID）
    post_checks = con.execute("""
        SELECT
            -- DQ-01 唯一性
            ROUND(100.0 * COUNT(DISTINCT employee_id) / NULLIF(COUNT(*), 0), 2) AS dq01_post,
            -- DQ-02 部门主数据一致性
            ROUND(100.0 * SUM(CASE WHEN dept_code != 'DEPT_UNKNOWN' THEN 1 ELSE 0 END) / NULLIF(COUNT(*), 0), 2) AS dq02_post,
            -- DQ-03 月薪完整性（含异常置空后的有效非空率，待业务补录）
            ROUND(100.0 * SUM(CASE WHEN monthly_income_valid IS NOT NULL THEN 1 ELSE 0 END) / NULLIF(COUNT(*), 0), 2) AS dq03_post,
            -- DQ-04 主管ID完整性（待HRBP补录）
            ROUND(100.0 * SUM(CASE WHEN manager_id IS NOT NULL THEN 1 ELSE 0 END) / NULLIF(COUNT(*), 0), 2) AS dq04_post,
            -- DQ-05 日期逻辑准确性（异常已置空隔离）
            ROUND(100.0 * SUM(CASE WHEN NOT (leave_date_valid IS NOT NULL AND leave_date_valid < hire_date) THEN 1 ELSE 0 END) / NULLIF(COUNT(*), 0), 2) AS dq05_post,
            -- DQ-06 薪资正值准确性（<=0 已置空隔离）
            ROUND(100.0 * SUM(CASE WHEN NOT (monthly_income_valid IS NOT NULL AND monthly_income_valid <= 0) THEN 1 ELSE 0 END) / NULLIF(COUNT(*), 0), 2) AS dq06_post
        FROM dwd_hr_roster_clean
    """).df().iloc[0].to_dict()

    post_rec = con.execute("""
        SELECT
            ROUND(100.0 * SUM(CASE WHEN employee_id IN (SELECT employee_id FROM dwd_hr_roster_clean) THEN 1 ELSE 0 END) / NULLIF(COUNT(*), 0), 2) AS dq07_post,
            ROUND(100.0 * SUM(CASE WHEN recruit_cost_cny IS NOT NULL THEN 1 ELSE 0 END) / NULLIF(COUNT(*), 0), 2) AS dq10_post
        FROM dwd_recruitment_clean
    """).df().iloc[0].to_dict()

    post_att = con.execute("""
        SELECT
            ROUND(100.0 * SUM(CASE WHEN employee_id NOT IN (SELECT employee_id FROM dwd_hr_roster_clean WHERE attrition_flag='Yes') THEN 1 ELSE 0 END) / NULLIF(COUNT(*), 0), 2) AS dq08_post,
            ROUND(100.0 * SUM(CASE WHEN overtime_hours_valid IS NULL OR (overtime_hours_valid >= 0 AND overtime_hours_valid <= 300) THEN 1 ELSE 0 END) / NULLIF(COUNT(*), 0), 2) AS dq09_post
        FROM dwd_attendance_clean
    """).df().iloc[0].to_dict()

    post_map = {
        "DQ-01": post_checks["dq01_post"],
        "DQ-02": post_checks["dq02_post"],
        "DQ-03": post_checks["dq03_post"],
        "DQ-04": post_checks["dq04_post"],
        "DQ-05": post_checks["dq05_post"],
        "DQ-06": post_checks["dq06_post"],
        "DQ-07": post_rec["dq07_post"],
        "DQ-08": post_att["dq08_post"],
        "DQ-09": post_att["dq09_post"],
        "DQ-10": post_rec["dq10_post"],
    }
    dqc_df["post_pass_rate"] = dqc_df["rule_id"].map(post_map)
    score_after = float(
        np.average(dqc_df["post_pass_rate"], weights=dqc_df["weight"])
    )

    # P0 关键阻断项治理前后得分
    p0_df = dqc_df[dqc_df["severity"] == "P0"]
    p0_failed_before = int(p0_df["failed_rows"].sum())

    return dqc_df, round(score_before, 2), round(score_after, 2), p0_failed_before


def main():
    con = duckdb.connect(str(DB_PATH))
    run_sql_pipeline(con)

    # 1. 数据质量评估与治理前后对比
    dqc_df, score_before, score_after, p0_failed_before = compute_dq_scores(con)
    dqc_df.to_csv(PROC_DIR / "dqc_rule_results.csv", index=False, encoding="utf-8-sig")

    ghost_df = con.execute("SELECT * FROM quarantine_ghost_attendance").df()
    ghost_df.to_csv(PROC_DIR / "quarantine_ghost_attendance.csv", index=False, encoding="utf-8-sig")

    orphan_df = con.execute("SELECT * FROM quarantine_recruitment_orphans").df()
    orphan_df.to_csv(PROC_DIR / "quarantine_recruitment_orphans.csv", index=False, encoding="utf-8-sig")

    sec_sample = con.execute("SELECT * FROM sec_view_hr_business_manager LIMIT 15").df()
    sec_sample.to_csv(PROC_DIR / "sec_view_sample_masked.csv", index=False, encoding="utf-8-sig")

    wide_df = con.execute("SELECT * FROM dws_hr_employee_wide").df()
    wide_df.to_csv(PROC_DIR / "dws_hr_employee_wide.csv", index=False, encoding="utf-8-sig")

    # 2. 治理前“同指标不同数”冲击对比（展示不治理主数据直接分组会有多少部门统计偏差）
    raw_dept_dist = con.execute("""
        SELECT Department AS raw_dept, COUNT(*) AS cnt
        FROM ods_hr_roster
        GROUP BY Department
        ORDER BY cnt DESC
    """).df()
    clean_dept_dist = con.execute("""
        SELECT std_dept_name, dept_name_cn, COUNT(*) AS cnt
        FROM dwd_hr_roster_clean
        GROUP BY std_dept_name, dept_name_cn
        ORDER BY cnt DESC
    """).df()

    # 3. 部门组织健康度与人效
    dept_health = con.execute("SELECT * FROM dm_dept_org_health ORDER BY active_headcount DESC").df()
    dept_health.to_csv(PROC_DIR / "dm_dept_org_health.csv", index=False, encoding="utf-8-sig")

    # 4. 招聘渠道质量与 ROI
    channel_roi = con.execute("SELECT * FROM dm_channel_roi").df()
    channel_roi.to_csv(PROC_DIR / "dm_channel_roi.csv", index=False, encoding="utf-8-sig")

    # 5. 岗位离职率拆解
    role_attr = con.execute("""
        SELECT
            job_role,
            dept_name_cn,
            COUNT(*) AS total_cnt,
            SUM(CASE WHEN attrition_flag = 'Yes' THEN 1 ELSE 0 END) AS attr_cnt,
            ROUND(100.0 * SUM(CASE WHEN attrition_flag = 'Yes' THEN 1 ELSE 0 END) / COUNT(*), 2) AS attr_rate_pct,
            ROUND(100.0 * SUM(CASE WHEN overtime_flag = 'Yes' THEN 1 ELSE 0 END) / COUNT(*), 2) AS ot_rate_pct,
            ROUND(AVG(monthly_income_valid), 0) AS avg_income
        FROM dws_hr_employee_wide
        GROUP BY job_role, dept_name_cn
        ORDER BY attr_rate_pct DESC
    """).df()

    # 6. 司龄生命周期离职率
    tenure_attr = con.execute("""
        SELECT
            tenure_band,
            COUNT(*) AS total_cnt,
            SUM(CASE WHEN attrition_flag = 'Yes' THEN 1 ELSE 0 END) AS attr_cnt,
            ROUND(100.0 * SUM(CASE WHEN attrition_flag = 'Yes' THEN 1 ELSE 0 END) / COUNT(*), 2) AS attr_rate_pct
        FROM dws_hr_employee_wide
        GROUP BY tenure_band
        ORDER BY CASE tenure_band
            WHEN '0-1年(融入期)' THEN 1
            WHEN '1-3年(成长期)' THEN 2
            WHEN '3-5年(成熟期)' THEN 3
            ELSE 4 END
    """).df()

    # 7. 加班 × 股票期权 交互效应（核心归因亮点）
    ot_stock_matrix = con.execute("""
        SELECT
            overtime_flag,
            CASE WHEN stock_option_level = 0 THEN '无期权(Level 0)' ELSE '有期权(Level 1-3)' END AS stock_group,
            COUNT(*) AS total_cnt,
            SUM(CASE WHEN attrition_flag = 'Yes' THEN 1 ELSE 0 END) AS attr_cnt,
            ROUND(100.0 * SUM(CASE WHEN attrition_flag = 'Yes' THEN 1 ELSE 0 END) / COUNT(*), 2) AS attr_rate_pct
        FROM dws_hr_employee_wide
        GROUP BY overtime_flag, stock_group
        ORDER BY overtime_flag DESC, stock_group
    """).df()

    # 统计显著性检验：加班 vs 离职 (卡方检验)
    ct_ot = pd.crosstab(wide_df["overtime_flag"], wide_df["attrition_flag"])
    chi2_ot, p_ot, _, _ = stats.chi2_contingency(ct_ot)

    # 统计显著性检验：无期权 vs 有期权 vs 离职 (卡方检验)
    has_stock = np.where(wide_df["stock_option_level"] == 0, "NoStock", "HasStock")
    ct_stock = pd.crosstab(has_stock, wide_df["attrition_flag"])
    chi2_stock, p_stock, _, _ = stats.chi2_contingency(ct_stock)

    # 统计显著性检验：离职 vs 在职月薪分布差异 (Mann-Whitney U 检验)
    inc_yes = wide_df.loc[(wide_df["attrition_flag"] == "Yes") & (wide_df["monthly_income_valid"].notna()), "monthly_income_valid"]
    inc_no = wide_df.loc[(wide_df["attrition_flag"] == "No") & (wide_df["monthly_income_valid"].notna()), "monthly_income_valid"]
    u_stat, p_income = stats.mannwhitneyu(inc_yes, inc_no, alternative="two-sided")

    # 8. 风险分层（risk_tier）区分度验证 & 当前在职高危 P0 干预名单统计
    risk_hist = con.execute("""
        SELECT
            risk_tier,
            COUNT(*) AS total_cnt,
            SUM(CASE WHEN attrition_flag = 'Yes' THEN 1 ELSE 0 END) AS attr_cnt,
            ROUND(100.0 * SUM(CASE WHEN attrition_flag = 'Yes' THEN 1 ELSE 0 END) / COUNT(*), 2) AS hist_attr_rate_pct,
            SUM(CASE WHEN attrition_flag = 'No' THEN 1 ELSE 0 END) AS active_cnt,
            SUM(CASE WHEN attrition_flag = 'No' AND is_high_performer = 1 THEN 1 ELSE 0 END) AS active_high_perf_cnt
        FROM dws_hr_employee_wide
        GROUP BY risk_tier
        ORDER BY hist_attr_rate_pct DESC
    """).df()

    ct_risk = pd.crosstab(wide_df["risk_tier"], wide_df["attrition_flag"])
    chi2_risk, p_risk, _, _ = stats.chi2_contingency(ct_risk)

    # 当前在职 P0 高危人群按部门拆分（供 HRBP 立即执行 1v1 访谈）
    active_p0_dept = con.execute("""
        SELECT
            dept_name_cn,
            COUNT(*) AS active_p0_cnt,
            SUM(is_high_performer) AS active_p0_high_perf_cnt,
            ROUND(AVG(monthly_income_valid), 0) AS avg_monthly_income,
            ROUND(AVG(recruit_cost_cny), 0) AS avg_recruit_cost
        FROM dws_hr_employee_wide
        WHERE attrition_flag = 'No' AND risk_tier = '高危(P0干预)'
        GROUP BY dept_name_cn
        ORDER BY active_p0_cnt DESC
    """).df()

    # 9. Break-even 留才干预盈亏平衡测算（基于当前在职 P0 高危人群）
    p0_active_df = wide_df[(wide_df["attrition_flag"] == "No") & (wide_df["risk_tier"] == "高危(P0干预)")]
    p0_active_cnt = int(len(p0_active_df))
    p0_avg_income = float(p0_active_df["monthly_income_valid"].mean())
    p0_avg_recruit_cost = float(p0_active_df["recruit_cost_cny"].mean())
    # 假设离职直接+间接替换成本按保守 3 个月月薪 / 中性 6 个月月薪（均含招聘+空岗+培训磨合）
    # 干预成本假设：每人投入 1,500 ~ 4,000 元/年（含非现金弹性工时/调休+定向补贴/培训）
    breakeven_rows = []
    for per_person_intervention in [1000, 2000, 3000, 5000]:
        total_invest = per_person_intervention * p0_active_cnt
        for replace_months in [3, 6]:
            # 注：IBM 数据集 MonthlyIncome 单位为 USD，此处按统一货币单位（记为元/月或等值货币单位）保持量纲一致
            single_replace_cost = p0_avg_income * replace_months
            min_saved_people = total_invest / single_replace_cost
            min_save_rate_pct = 100.0 * min_saved_people / p0_active_cnt
            breakeven_rows.append({
                "intervention_cost_per_hc": per_person_intervention,
                "total_budget": round(total_invest, 0),
                "replace_cost_months": replace_months,
                "single_replace_cost": round(single_replace_cost, 0),
                "breakeven_saved_hc": round(min_saved_people, 1),
                "breakeven_save_rate_pct": round(min_save_rate_pct, 2),
            })

    # 汇总核心指标 JSON
    total_clean = int(len(wide_df))
    total_active = int((wide_df["attrition_flag"] == "No").sum())
    total_attr = int((wide_df["attrition_flag"] == "Yes").sum())
    overall_attr_rate = round(100.0 * total_attr / total_clean, 2)

    summary = {
        "dataset_overview": {
            "raw_roster_rows": int(con.execute("SELECT COUNT(*) FROM ods_hr_roster").fetchone()[0]),
            "clean_employees": total_clean,
            "active_employees": total_active,
            "attrition_employees": total_attr,
            "overall_attrition_rate_pct": overall_attr_rate,
            "raw_dept_distinct_values": int(len(raw_dept_dist)),
            "clean_dept_distinct_values": int(len(clean_dept_dist)),
        },
        "data_governance_dqc": {
            "weighted_score_before": score_before,
            "weighted_score_after": score_after,
            "score_lift": round(score_after - score_before, 2),
            "p0_failed_rows_before": p0_failed_before,
            "ghost_attendance_count": int(len(ghost_df)),
            "recruitment_orphan_count": int(len(orphan_df)),
            "rules": dqc_df.to_dict(orient="records"),
            "raw_dept_fragmentation": raw_dept_dist.to_dict(orient="records"),
        },
        "org_health_by_dept": dept_health.to_dict(orient="records"),
        "channel_roi": channel_roi.to_dict(orient="records"),
        "attrition_by_role": role_attr.to_dict(orient="records"),
        "attrition_by_tenure": tenure_attr.to_dict(orient="records"),
        "overtime_x_stock_matrix": ot_stock_matrix.to_dict(orient="records"),
        "statistical_tests": {
            "overtime_vs_attrition_chi2": round(float(chi2_ot), 2),
            "overtime_vs_attrition_p": float(f"{p_ot:.2e}"),
            "stock_vs_attrition_chi2": round(float(chi2_stock), 2),
            "stock_vs_attrition_p": float(f"{p_stock:.2e}"),
            "income_attrition_median_yes": round(float(inc_yes.median()), 0),
            "income_attrition_median_no": round(float(inc_no.median()), 0),
            "income_mannwhitney_p": float(f"{p_income:.2e}"),
            "risk_tier_chi2": round(float(chi2_risk), 2),
            "risk_tier_p": float(f"{p_risk:.2e}"),
        },
        "risk_tier_summary": risk_hist.to_dict(orient="records"),
        "active_p0_by_dept": active_p0_dept.to_dict(orient="records"),
        "breakeven_retention_matrix": {
            "p0_active_headcount": p0_active_cnt,
            "p0_avg_monthly_income": round(p0_avg_income, 0),
            "p0_avg_recruit_cost": round(p0_avg_recruit_cost, 0),
            "scenarios": breakeven_rows,
        },
    }

    summary_path = PROC_DIR / "verified_metrics_summary.json"
    summary_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")

    print("\n================ 核心治理与分析结果速览 ================")
    print(f"1. 数据质量加权健康分：{score_before} -> {score_after} (+{round(score_after - score_before, 2)} 分)")
    print(f"   P0 阻断级缺陷数：{p0_failed_before} 条（含 {len(ghost_df)} 名已离职幽灵考勤员工）")
    print(f"   部门主数据碎片：{len(raw_dept_dist)} 种脏写法 -> 统一为 {len(clean_dept_dist)} 个标准部门")
    print(f"2. 全公司整体离职率：{overall_attr_rate}% ({total_attr}/{total_clean})")
    print(f"3. 关键统计检验：加班×离职 p={p_ot:.2e} | 期权×离职 p={p_stock:.2e} | 月薪差异 p={p_income:.2e}")
    print(f"4. 风险预警分层：高危(P0干预) 当前在职 {p0_active_cnt} 人，历史离职率见 JSON 明细")
    print(f"[OK] 全量实测指标已保存至: {summary_path}")


if __name__ == "__main__":
    main()
