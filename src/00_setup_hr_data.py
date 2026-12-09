"""
Step 0: 下载 IBM HR 原始数据集，并生成模拟企业多系统 HRIS 数据底座（4 张原始表）
输出目录：data/raw/
  1. WA_Fn-UseC_-HR-Employee-Attrition.csv (IBM 原始公开数据)
  2. raw_hr_roster.csv                     (HRIS 员工花名册表，含主数据/唯一性/完整性/准确性/明文隐私问题)
  3. raw_org_headcount.csv                 (组织架构与年度编制 HC 主数据表)
  4. raw_recruitment_cost.csv              (ATS 招聘渠道与成本表，含外键断链与缺失值)
  5. raw_attendance_monthly.csv            (OA 月度考勤表，含跨系统幽灵员工与异常加班工时)
"""

import os
import shutil
from pathlib import Path
import numpy as np
import pandas as pd

# 基于脚本位置自动推导项目根目录，无硬编码绝对路径
PROJECT_ROOT = Path(__file__).resolve().parent.parent
RAW_DIR = PROJECT_ROOT / "data" / "raw"
RAW_DIR.mkdir(parents=True, exist_ok=True)

LOCAL_IBM_CSV = RAW_DIR / "WA_Fn-UseC_-HR-Employee-Attrition.csv"
GITHUB_URLS = [
    "https://raw.githubusercontent.com/mrc03/IBM-HR-Analytics-Employee-Attrition-Performance/master/WA_Fn-UseC_-HR-Employee-Attrition.csv",
    "https://raw.githubusercontent.com/nelson-wu/employee-attrition-ml/master/WA_Fn-UseC_-HR-Employee-Attrition.csv",
]


def load_or_download_ibm_hr() -> pd.DataFrame:
    if LOCAL_IBM_CSV.exists():
        print(f"[INFO] 读取本地缓存 IBM HR 数据集: {LOCAL_IBM_CSV}")
        return pd.read_csv(LOCAL_IBM_CSV)

    # 优先尝试 kagglehub
    try:
        import kagglehub
        print("[INFO] 尝试通过 kagglehub 下载 IBM HR 数据集...")
        cache_dir = Path(kagglehub.dataset_download("pavansubhasht/ibm-hr-analytics-attrition-dataset"))
        for f in cache_dir.rglob("*.csv"):
            shutil.copy2(f, LOCAL_IBM_CSV)
            print(f"[INFO] 已从 kagglehub 复制至: {LOCAL_IBM_CSV}")
            return pd.read_csv(LOCAL_IBM_CSV)
    except Exception as e:
        print(f"[WARN] kagglehub 下载失败 ({e})，切换至 GitHub Raw 镜像...")

    # Fallback: GitHub Raw
    for url in GITHUB_URLS:
        try:
            print(f"[INFO] 正在拉取: {url}")
            df_raw = pd.read_csv(url)
            df_raw.to_csv(LOCAL_IBM_CSV, index=False, encoding="utf-8-sig")
            print(f"[INFO] 已缓存至: {LOCAL_IBM_CSV}")
            return df_raw
        except Exception as e:
            print(f"[WARN] 镜像拉取失败: {e}")

    raise RuntimeError("无法自动下载 IBM HR 数据集，请手动放置 WA_Fn-UseC_-HR-Employee-Attrition.csv 至 data/raw/")


def main():
    np.random.seed(42)
    df = load_or_download_ibm_hr()
    n = len(df)
    print(f"[OK] IBM HR 原始数据加载成功：{n} 行 × {df.shape[1]} 列")

    # ==========================================================
    # 表 1: HRIS 员工花名册表 (raw_hr_roster.csv)
    # ==========================================================
    roster = df[[
        "EmployeeNumber", "Age", "Gender", "EducationField", "MaritalStatus",
        "Department", "JobRole", "JobLevel", "BusinessTravel", "DistanceFromHome",
        "MonthlyIncome", "PercentSalaryHike", "StockOptionLevel",
        "TotalWorkingYears", "YearsAtCompany", "YearsInCurrentRole",
        "YearsSinceLastPromotion", "YearsWithCurrManager",
        "PerformanceRating", "JobSatisfaction", "EnvironmentSatisfaction",
        "WorkLifeBalance", "OverTime", "Attrition"
    ]].copy()

    # 基准统计日设为 2026-11-30
    base_date = pd.Timestamp("2026-11-30")
    hire_offsets = (roster["YearsAtCompany"] * 365 + np.random.randint(0, 365, size=n)).astype(int)
    roster["HireDate"] = [base_date - pd.Timedelta(days=int(d)) for d in hire_offsets]

    leave_dates = []
    statuses = []
    for _, row in roster.iterrows():
        if row["Attrition"] == "Yes":
            leave_offset = np.random.randint(30, 360)
            l_date = base_date - pd.Timedelta(days=int(leave_offset))
            if l_date <= row["HireDate"]:
                l_date = row["HireDate"] + pd.Timedelta(days=45)
            leave_dates.append(l_date.strftime("%Y-%m-%d"))
            statuses.append("已离职")
        else:
            leave_dates.append(None)
            if (base_date - row["HireDate"]).days < 180:
                statuses.append("试用期")
            else:
                statuses.append("在职")

    roster["HireDate"] = roster["HireDate"].dt.strftime("%Y-%m-%d")
    roster["LeaveDate"] = leave_dates
    roster["EmploymentStatus"] = statuses

    # 直属主管 ID（同公司高职级池随机分配）
    mgr_pool = roster[roster["JobLevel"] >= 3]["EmployeeNumber"].values
    roster["ManagerID"] = np.random.choice(mgr_pool, size=n)

    # 模拟明文敏感字段（用于后续 L1-L4 安全分级与脱敏视图）
    roster["Phone"] = [
        f"1{np.random.choice(['38', '39', '58', '86', '88'])}{np.random.randint(10000000, 99999999)}"
        for _ in range(n)
    ]
    roster["IDCard_Mock"] = [
        f"310104{np.random.randint(1975, 2002)}{np.random.randint(1, 13):02d}"
        f"{np.random.randint(1, 29):02d}{np.random.randint(1000, 9999)}"
        for _ in range(n)
    ]

    # --- 注入 5 类企业常见主数据与质量脏数据 ---
    # [DQ-01 一致性/主数据] 90 条部门名称混用历史别名、大小写、尾部空格
    dirty_dept_idx = np.random.choice(roster.index, size=90, replace=False)
    for idx in dirty_dept_idx:
        d = roster.loc[idx, "Department"]
        if d == "Research & Development":
            roster.loc[idx, "Department"] = np.random.choice(["R&D", "研发部", "Research & Development "])
        elif d == "Sales":
            roster.loc[idx, "Department"] = np.random.choice(["销售中心", "sales", "Sales "])
        elif d == "Human Resources":
            roster.loc[idx, "Department"] = np.random.choice(["HR", "人力资源部"])

    # [DQ-02 完整性] 58 条主管 ID 缺失 (~4%), 44 条月薪缺失 (~3%)
    roster.loc[np.random.choice(roster.index, size=58, replace=False), "ManagerID"] = np.nan
    roster.loc[np.random.choice(roster.index, size=44, replace=False), "MonthlyIncome"] = np.nan

    # [DQ-03 准确性] 5 条离职日期早于入职日期
    attrition_idx = roster[roster["Attrition"] == "Yes"].index
    bad_date_idx = np.random.choice(attrition_idx, size=5, replace=False)
    roster.loc[bad_date_idx, "LeaveDate"] = "2010-01-01"

    # [DQ-04 准确性] 4 条月薪 <= 0（仅在非缺失行中选择，避免覆盖缺失值计数）
    valid_sal_idx = roster[roster["MonthlyIncome"].notna()].index
    bad_sal_idx = np.random.choice(valid_sal_idx, size=4, replace=False)
    roster.loc[bad_sal_idx, "MonthlyIncome"] = [-5000.0, 0.0, -1200.0, 0.0]

    # [DQ-05 唯一性] 随机复制 8 条记录造成重复工号（模拟系统同步重复）
    dup_rows = roster.sample(8, random_state=42)
    roster_dirty = pd.concat([roster, dup_rows], ignore_index=True)

    roster_path = RAW_DIR / "raw_hr_roster.csv"
    roster_dirty.to_csv(roster_path, index=False, encoding="utf-8-sig")

    # ==========================================================
    # 表 2: 组织架构与年度编制主数据表 (raw_org_headcount.csv)
    # ==========================================================
    org_df = pd.DataFrame([
        {
            "DeptCode": "DEPT_RD",
            "StdDeptName": "Research & Development",
            "DeptNameCN": "研发中心",
            "LegacyNames": "R&D|研发部|Research & Development ",
            "BudgetHC": 860,
            "AnnualRevenueContribution_Wan": 68000,
            "DeptHead": "张伟",
        },
        {
            "DeptCode": "DEPT_SL",
            "StdDeptName": "Sales",
            "DeptNameCN": "销售中心",
            "LegacyNames": "销售中心|sales|Sales ",
            "BudgetHC": 380,
            "AnnualRevenueContribution_Wan": 52000,
            "DeptHead": "李敏",
        },
        {
            "DeptCode": "DEPT_HR",
            "StdDeptName": "Human Resources",
            "DeptNameCN": "人力资源部",
            "LegacyNames": "HR|人力资源部",
            "BudgetHC": 58,
            "AnnualRevenueContribution_Wan": 0,
            "DeptHead": "王芳",
        },
    ])
    org_path = RAW_DIR / "raw_org_headcount.csv"
    org_df.to_csv(org_path, index=False, encoding="utf-8-sig")

    # ==========================================================
    # 表 3: ATS 招聘渠道与成本表 (raw_recruitment_cost.csv)
    # ==========================================================
    channels, costs, fill_days, probation_pass = [], [], [], []
    for _, row in df.iterrows():
        lvl = row["JobLevel"]
        attr = row["Attrition"]
        if lvl >= 3:
            ch = np.random.choice(["猎头", "内推", "社招平台"], p=[0.50, 0.30, 0.20])
        elif attr == "Yes":
            ch = np.random.choice(["社招平台", "猎头", "内推", "校招", "官网直投"], p=[0.48, 0.15, 0.12, 0.15, 0.10])
        else:
            ch = np.random.choice(["内推", "社招平台", "校招", "猎头", "官网直投"], p=[0.35, 0.28, 0.18, 0.09, 0.10])

        cost_map = {
            "猎头": np.random.randint(18000, 45000),
            "社招平台": np.random.randint(3500, 8500),
            "内推": np.random.randint(2000, 5000),
            "校招": np.random.randint(2500, 6000),
            "官网直投": np.random.randint(500, 1500),
        }
        days_map = {
            "猎头": np.random.randint(35, 75),
            "社招平台": np.random.randint(15, 35),
            "内推": np.random.randint(12, 28),
            "校招": np.random.randint(25, 50),
            "官网直投": np.random.randint(18, 40),
        }
        channels.append(ch)
        costs.append(float(cost_map[ch]))
        fill_days.append(int(days_map[ch]))
        p_pass = 0.86 if ch == "社招平台" else (0.97 if ch == "内推" else 0.93)
        probation_pass.append(np.random.choice(["通过", "未通过"], p=[p_pass, 1 - p_pass]))

    recruit_df = pd.DataFrame({
        "EmployeeNumber": df["EmployeeNumber"],
        "Channel": channels,
        "RecruitCost_CNY": costs,
        "TimeToFillDays": fill_days,
        "ProbationPassed": probation_pass,
    })

    # [DQ-06 完整性 & 外键一致性] 5 条招聘成本缺失 + 3 条孤儿工号
    recruit_df.loc[np.random.choice(recruit_df.index, size=5, replace=False), "RecruitCost_CNY"] = np.nan
    orphan_rows = pd.DataFrame({
        "EmployeeNumber": [999001, 999002, 999003],
        "Channel": ["社招平台", "猎头", "内推"],
        "RecruitCost_CNY": [5200.0, 28000.0, 3000.0],
        "TimeToFillDays": [22, 45, 18],
        "ProbationPassed": ["通过", "通过", "未通过"],
    })
    recruit_df = pd.concat([recruit_df, orphan_rows], ignore_index=True)

    recruit_path = RAW_DIR / "raw_recruitment_cost.csv"
    recruit_df.to_csv(recruit_path, index=False, encoding="utf-8-sig")

    # ==========================================================
    # 表 4: OA 月度考勤汇总表 (raw_attendance_monthly.csv)
    # ==========================================================
    active_df = df[df["Attrition"] == "No"].copy()
    # [DQ-07 跨系统一致性] 15 名已离职员工仍出现在最新月考勤中（幽灵员工风险）
    ghost_df = df[df["Attrition"] == "Yes"].sample(15, random_state=42).copy()
    att_base = pd.concat([active_df, ghost_df], ignore_index=True)

    ot_hours = [
        round(float(np.random.uniform(28, 68)), 1) if ot == "Yes" else round(float(np.random.uniform(0, 14)), 1)
        for ot in att_base["OverTime"]
    ]
    attendance_df = pd.DataFrame({
        "EmployeeNumber": att_base["EmployeeNumber"],
        "StatMonth": "2026-11",
        "WorkDays": np.random.choice([20, 21, 22], size=len(att_base), p=[0.10, 0.20, 0.70]),
        "LateCount": np.random.choice([0, 1, 2, 3, 5], size=len(att_base), p=[0.65, 0.18, 0.10, 0.05, 0.02]),
        "AbsentDays": np.random.choice([0.0, 0.5, 1.0, 2.0], size=len(att_base), p=[0.88, 0.05, 0.05, 0.02]),
        "OvertimeHours": ot_hours,
    })

    # [DQ-08 准确性] 4 条异常加班工时（负数或超过单月物理上限 300 小时）
    bad_ot_idx = np.random.choice(attendance_df.index, size=4, replace=False)
    attendance_df.loc[bad_ot_idx, "OvertimeHours"] = [-12.5, 380.0, -4.0, 520.0]

    att_path = RAW_DIR / "raw_attendance_monthly.csv"
    attendance_df.to_csv(att_path, index=False, encoding="utf-8-sig")

    print("\n[DONE] 4 张模拟企业多系统 HRIS 数据表已生成：")
    print(f"  1. {roster_path.name:28s} -> {len(roster_dirty)} 行")
    print(f"  2. {org_path.name:28s} -> {len(org_df)} 行")
    print(f"  3. {recruit_path.name:28s} -> {len(recruit_df)} 行")
    print(f"  4. {att_path.name:28s} -> {len(attendance_df)} 行")


if __name__ == "__main__":
    main()
