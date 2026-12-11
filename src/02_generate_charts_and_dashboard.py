"""
Step 2: 基于 verified_metrics_summary.json 动态生成 5 张结论导向 PNG 业务图表
以及 1 个本地双击即可打开的单文件 ECharts 交互式治理与运营看板 (outputs/hr_governance_ops_dashboard.html)
"""

import json
from pathlib import Path
import matplotlib.pyplot as plt
import matplotlib.ticker as mtick
import numpy as np
import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parent.parent
PROC_DIR = PROJECT_ROOT / "data" / "processed"
OUT_DIR = PROJECT_ROOT / "outputs"
FIG_DIR = OUT_DIR / "figures"
FIG_DIR.mkdir(parents=True, exist_ok=True)

# 统一视觉配色与中文字体配置
plt.rcParams["font.sans-serif"] = ["Microsoft YaHei", "SimHei", "DejaVu Sans"]
plt.rcParams["axes.unicode_minus"] = False

PALETTE = {
    "navy": "#1E3A5F",
    "blue": "#2E75B6",
    "teal": "#0D9488",
    "amber": "#D97706",
    "red": "#DC2626",
    "slate": "#64748B",
    "light_gray": "#E2E8F0",
    "bg": "#FFFFFF",
}


def style_ax(ax):
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.spines["left"].set_color("#CBD5E1")
    ax.spines["bottom"].set_color("#CBD5E1")
    ax.tick_params(colors="#334155", labelsize=10)
    ax.grid(axis="y", linestyle="--", alpha=0.35, color="#94A3B8")
    ax.set_axisbelow(True)


def chart_01_dq_governance(summary: dict):
    rules = pd.DataFrame(summary["data_governance_dqc"]["rules"])
    rules["label"] = rules["rule_id"] + " " + rules["dimension"] + " (" + rules["severity"] + ")"
    rules = rules.sort_values("pass_rate", ascending=True)

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(14, 5.8), gridspec_kw={"width_ratios": [1.45, 1]})
    fig.patch.set_facecolor(PALETTE["bg"])

    # 左图：治理前后通过率哑铃/分组条形图
    y = np.arange(len(rules))
    h = 0.36
    ax1.barh(y - h / 2, rules["pass_rate"], height=h, color=PALETTE["amber"], alpha=0.85, label="治理前通过率 (%)")
    ax1.barh(y + h / 2, rules["post_pass_rate"], height=h, color=PALETTE["teal"], alpha=0.9, label="治理后通过率 (%)")

    for i, (_, r) in enumerate(rules.iterrows()):
        ax1.text(r["pass_rate"] - 0.3, i - h / 2, f"{r['pass_rate']:.2f}%", va="center", ha="right", fontsize=8.5, color="#78350F", fontweight="bold")
        ax1.text(r["post_pass_rate"] + 0.15, i + h / 2, f"{r['post_pass_rate']:.2f}%", va="center", ha="left", fontsize=8.5, color="#115E59", fontweight="bold")

    ax1.set_yticks(y)
    ax1.set_yticklabels(rules["label"], fontsize=9.5)
    ax1.set_xlim(90, 102.8)
    ax1.set_xlabel("规则通过率 (%)", fontsize=10, color="#334155")
    ax1.set_title("10 条 DQC 规则治理前后通过率对比（不捏造缺失值，异常/冲突全部清零）", fontsize=11, fontweight="bold", color=PALETTE["navy"], pad=26)
    ax1.legend(loc="upper center", bbox_to_anchor=(0.5, 1.09), ncol=2, frameon=True, facecolor="white", edgecolor="#E2E8F0")
    style_ax(ax1)
    ax1.grid(axis="x", linestyle="--", alpha=0.35, color="#94A3B8")
    ax1.grid(axis="y", visible=False)

    # 右图：按严重级别统计治理前缺陷分布
    sev_agg = rules.groupby("severity", as_index=False)["failed_rows"].sum()
    sev_order = ["P0", "P1", "P2"]
    sev_agg["severity"] = pd.Categorical(sev_agg["severity"], categories=sev_order, ordered=True)
    sev_agg = sev_agg.sort_values("severity")
    colors = [PALETTE["red"], PALETTE["amber"], PALETTE["blue"]]
    bars = ax2.bar(sev_agg["severity"], sev_agg["failed_rows"], color=colors, width=0.52, alpha=0.9)
    for bar, sev in zip(bars, sev_agg["severity"]):
        v = int(bar.get_height())
        sla = {"P0": "SLA: 2h阻断", "P1": "SLA: 24h告警", "P2": "SLA: 72h补录"}[sev]
        ax2.text(bar.get_x() + bar.get_width() / 2, v + 3, f"{v} 条\n({sla})", ha="center", va="bottom", fontsize=9.5, fontweight="bold", color="#1E293B")

    ax2.set_ylim(0, max(sev_agg["failed_rows"]) * 1.28)
    ax2.set_ylabel("检出缺陷记录数 (条)", fontsize=10, color="#334155")
    ax2.set_title("治理前缺陷严重级别分布（32 条 P0 含 15 名幽灵考勤员工）", fontsize=11, fontweight="bold", color=PALETTE["navy"], pad=10)
    style_ax(ax2)

    fig.suptitle(
        f"数据治理全景：加权健康分 {summary['data_governance_dqc']['weighted_score_before']} → "
        f"{summary['data_governance_dqc']['weighted_score_after']}，部门主数据 11 种脏写法收口至 3 个标准域",
        fontsize=13, fontweight="bold", color=PALETTE["navy"], y=0.98
    )
    plt.tight_layout(rect=[0, 0, 1, 0.94])
    plt.savefig(FIG_DIR / "01_dq_governance_before_after.png", dpi=180)
    plt.close()


def chart_02_dept_and_role(summary: dict):
    dept_df = pd.DataFrame(summary["org_health_by_dept"])
    role_df = pd.DataFrame(summary["attrition_by_role"])
    # 按岗位聚合（合并不同部门的 Manager）或直接保留部门后缀以清晰展示
    role_df["role_label"] = role_df.apply(
        lambda r: f"{r['job_role']} ({r['dept_name_cn'][:2]})" if r["job_role"] == "Manager" else r["job_role"],
        axis=1
    )
    role_df = role_df.sort_values("attr_rate_pct", ascending=True)

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(14, 5.8), gridspec_kw={"width_ratios": [1, 1.35]})
    fig.patch.set_facecolor(PALETTE["bg"])

    # 左图：部门离职率 vs 编制使用率
    x = np.arange(len(dept_df))
    w = 0.34
    b1 = ax1.bar(x - w / 2, dept_df["hc_utilization_pct"], width=w, color=PALETTE["blue"], label="编制使用率 (%)")
    ax1_r = ax1.twinx()
    b2 = ax1_r.bar(x + w / 2, dept_df["attrition_rate_pct"], width=w, color=PALETTE["red"], alpha=0.85, label="部门离职率 (%)")

    for bar in b1:
        v = bar.get_height()
        ax1.text(bar.get_x() + bar.get_width() / 2, v + 1.2, f"{v:.1f}%", ha="center", va="bottom", fontsize=9, color=PALETTE["navy"], fontweight="bold")
    for bar in b2:
        v = bar.get_height()
        ax1_r.text(bar.get_x() + bar.get_width() / 2, v + 0.5, f"{v:.2f}%", ha="center", va="bottom", fontsize=9, color=PALETTE["red"], fontweight="bold")

    ax1.set_xticks(x)
    ax1.set_xticklabels(dept_df["dept_name_cn"], fontsize=10.5, fontweight="bold")
    ax1.set_ylim(0, 115)
    ax1_r.set_ylim(0, 28)
    ax1.set_ylabel("编制使用率 (%)", color=PALETTE["blue"], fontsize=10)
    ax1_r.set_ylabel("离职率 (%)", color=PALETTE["red"], fontsize=10)
    ax1.set_title("各部门编制使用率 vs 离职率", fontsize=11, fontweight="bold", color=PALETTE["navy"], pad=10)
    style_ax(ax1)
    ax1_r.spines["top"].set_visible(False)

    lines1, labels1 = ax1.get_legend_handles_labels()
    lines2, labels2 = ax1_r.get_legend_handles_labels()
    ax1.legend(lines1 + lines2, labels1 + labels2, loc="upper right", frameon=True, facecolor="white")

    # 右图：岗位离职率排行
    overall_rate = summary["dataset_overview"]["overall_attrition_rate_pct"]
    bar_colors = [PALETTE["red"] if v >= 20 else (PALETTE["amber"] if v >= overall_rate else PALETTE["slate"]) for v in role_df["attr_rate_pct"]]
    ax2.barh(role_df["role_label"], role_df["attr_rate_pct"], color=bar_colors, height=0.62, alpha=0.9)
    ax2.axvline(overall_rate, color=PALETTE["navy"], linestyle="--", linewidth=1.4, label=f"全公司基线 ({overall_rate}%)")

    for i, (_, r) in enumerate(role_df.iterrows()):
        ax2.text(r["attr_rate_pct"] + 0.6, i, f"{r['attr_rate_pct']:.2f}% (n={int(r['total_cnt'])})", va="center", fontsize=8.8, color="#1E293B")

    ax2.set_xlim(0, 48)
    ax2.set_xlabel("岗位离职率 (%)", fontsize=10)
    ax2.set_title("岗位离职率严重极化：一线销售代表达 39.76%，管理层不足 6%", fontsize=11, fontweight="bold", color=PALETTE["navy"], pad=10)
    ax2.legend(loc="lower right", frameon=True, facecolor="white")
    style_ax(ax2)
    ax2.grid(axis="x", linestyle="--", alpha=0.35, color="#94A3B8")
    ax2.grid(axis="y", visible=False)

    fig.suptitle("组织健康度诊断：销售中心离职率居首 (20.63%)，流失高度集中于一线基层岗位", fontsize=13, fontweight="bold", color=PALETTE["navy"], y=0.98)
    plt.tight_layout(rect=[0, 0, 1, 0.94])
    plt.savefig(FIG_DIR / "02_dept_health_and_role_attrition.png", dpi=180)
    plt.close()


def chart_03_overtime_stock_and_tenure(summary: dict):
    ot_df = pd.DataFrame(summary["overtime_x_stock_matrix"])
    tenure_df = pd.DataFrame(summary["attrition_by_tenure"])

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(14, 5.5))
    fig.patch.set_facecolor(PALETTE["bg"])

    # 左图：加班 × 期权 2×2 交互效应
    groups = ["不加班 (No)", "经常加班 (Yes)"]
    no_stock_vals = [
        ot_df[(ot_df["overtime_flag"] == "No") & (ot_df["stock_group"] == "无期权(Level 0)")]["attr_rate_pct"].values[0],
        ot_df[(ot_df["overtime_flag"] == "Yes") & (ot_df["stock_group"] == "无期权(Level 0)")]["attr_rate_pct"].values[0],
    ]
    has_stock_vals = [
        ot_df[(ot_df["overtime_flag"] == "No") & (ot_df["stock_group"] == "有期权(Level 1-3)")]["attr_rate_pct"].values[0],
        ot_df[(ot_df["overtime_flag"] == "Yes") & (ot_df["stock_group"] == "有期权(Level 1-3)")]["attr_rate_pct"].values[0],
    ]

    x = np.arange(len(groups))
    w = 0.34
    b1 = ax1.bar(x - w / 2, no_stock_vals, width=w, color=PALETTE["red"], alpha=0.88, label="无期权激励 (Level 0)")
    b2 = ax1.bar(x + w / 2, has_stock_vals, width=w, color=PALETTE["teal"], alpha=0.88, label="有期权激励 (Level 1-3)")

    for bar in list(b1) + list(b2):
        v = bar.get_height()
        ax1.text(bar.get_x() + bar.get_width() / 2, v + 1.0, f"{v:.2f}%", ha="center", va="bottom", fontsize=10, fontweight="bold", color="#1E293B")

    ax1.annotate(
        "7.2 倍剪刀差！\n加班且无期权离职率高达 45.05%\n有期权可直降 25.8 pct",
        xy=(1 - w / 2, 44.5), xytext=(-0.38, 33.5),
        arrowprops=dict(arrowstyle="->", color=PALETTE["red"], lw=1.5, connectionstyle="arc3,rad=-0.12"),
        fontsize=9.2, fontweight="bold", color=PALETTE["red"],
        bbox=dict(boxstyle="round,pad=0.45", facecolor="#FEF2F2", edgecolor=PALETTE["red"], alpha=0.95)
    )

    ax1.set_xticks(x)
    ax1.set_xticklabels(groups, fontsize=10.5, fontweight="bold")
    ax1.set_ylim(0, 54)
    ax1.set_ylabel("离职率 (%)", fontsize=10)
    ax1.set_title("加班 × 期权交互归因（χ² 检验均 p < 1e-12）", fontsize=11, fontweight="bold", color=PALETTE["navy"], pad=10)
    ax1.legend(loc="upper left", frameon=True, facecolor="white")
    style_ax(ax1)

    # 右图：司龄生命周期离职断崖
    bars = ax2.bar(tenure_df["tenure_band"], tenure_df["attr_rate_pct"], width=0.52,
                   color=[PALETTE["red"], PALETTE["amber"], PALETTE["blue"], PALETTE["teal"]], alpha=0.88)
    ax2.plot(tenure_df["tenure_band"], tenure_df["attr_rate_pct"], color=PALETTE["navy"], marker="o", linewidth=2, markersize=6)

    for bar, (_, r) in zip(bars, tenure_df.iterrows()):
        v = bar.get_height()
        ax2.text(bar.get_x() + bar.get_width() / 2, v + 2.3, f"{v:.2f}%\n({int(r['attr_cnt'])}/{int(r['total_cnt'])})",
                 ha="center", va="bottom", fontsize=9.2, fontweight="bold", color="#1E293B")

    ax2.set_ylim(0, 44)
    ax2.set_ylabel("离职率 (%)", fontsize=10)
    ax2.set_title("司龄生命周期曲线：0-1年融入期离职率 (34.88%) 为资深期 3.2 倍", fontsize=11, fontweight="bold", color=PALETTE["navy"], pad=10)
    style_ax(ax2)

    fig.suptitle("核心流失根因：不是单纯因为“加班”，而是“高加班 + 无长期绑定”与“首年融入断层”", fontsize=13, fontweight="bold", color=PALETTE["navy"], y=0.98)
    plt.tight_layout(rect=[0, 0, 1, 0.94])
    plt.savefig(FIG_DIR / "03_overtime_stock_interaction_and_tenure.png", dpi=180)
    plt.close()


def chart_04_channel_roi(summary: dict):
    ch_df = pd.DataFrame(summary["channel_roi"]).sort_values("effective_retained_cost_cny", ascending=True)

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(14, 5.5))
    fig.patch.set_facecolor(PALETTE["bg"])

    # 左图：单次招聘成本 vs 有效留存单人成本
    x = np.arange(len(ch_df))
    w = 0.36
    b1 = ax1.bar(x - w / 2, ch_df["avg_cost_per_hire_cny"] / 1000.0, width=w, color=PALETTE["slate"], alpha=0.75, label="表面单次招聘成本 (千元)")
    b2 = ax1.bar(x + w / 2, ch_df["effective_retained_cost_cny"] / 1000.0, width=w, color=PALETTE["blue"], alpha=0.92, label="有效留存单人成本 (千元)")

    for bar in b1:
        v = bar.get_height()
        ax1.text(bar.get_x() + bar.get_width() / 2, v + 0.6, f"{v:.1f}k", ha="center", va="bottom", fontsize=8.8, color="#475569")
    for bar in b2:
        v = bar.get_height()
        ax1.text(bar.get_x() + bar.get_width() / 2, v + 0.6, f"{v:.1f}k", ha="center", va="bottom", fontsize=8.8, fontweight="bold", color=PALETTE["navy"])

    ax1.set_xticks(x)
    ax1.set_xticklabels(ch_df["channel"], fontsize=10, fontweight="bold")
    ax1.set_ylim(0, max(ch_df["effective_retained_cost_cny"]) / 1000.0 * 1.18)
    ax1.set_ylabel("单人获取成本 (千元 CNY)", fontsize=10)
    ax1.set_title("表面成本 vs 真实有效留存成本（社招平台损耗最严重）", fontsize=11, fontweight="bold", color=PALETTE["navy"], pad=10)
    ax1.legend(loc="upper left", frameon=True, facecolor="white")
    style_ax(ax1)

    # 右图：质量矩阵（留存率 vs 高绩效占比，气泡大小=入职人数）
    colors_map = {
        "内推": PALETTE["teal"],
        "校招": PALETTE["blue"],
        "官网直投": PALETTE["slate"],
        "猎头": PALETTE["amber"],
        "社招平台": PALETTE["red"],
    }
    for _, r in ch_df.iterrows():
        c = colors_map.get(r["channel"], PALETTE["blue"])
        ax2.scatter(r["retention_rate_pct"], r["high_perf_rate_pct"], s=r["hired_count"] * 2.2, color=c, alpha=0.82, edgecolors="white", linewidth=1.5)
        offset_y = 0.8 if r["channel"] != "猎头" else -1.2
        ax2.text(
            r["retention_rate_pct"], r["high_perf_rate_pct"] + offset_y,
            f"{r['channel']}\n(n={int(r['hired_count'])}, 周期{r['avg_time_to_fill_days']:.0f}天)",
            ha="center", va="center", fontsize=9, fontweight="bold", color="#1E293B"
        )

    ax2.axvline(ch_df["retention_rate_pct"].mean(), color="#94A3B8", linestyle="--", linewidth=1)
    ax2.axhline(ch_df["high_perf_rate_pct"].mean(), color="#94A3B8", linestyle="--", linewidth=1)
    ax2.set_xlim(71, 95)
    ax2.set_ylim(8.5, 20)
    ax2.set_xlabel("在职留存率 (%)", fontsize=10)
    ax2.set_ylabel("高绩效员工占比 (%)", fontsize=10)
    ax2.set_title("招聘渠道质量四象限（气泡大小 = 入职人数）", fontsize=11, fontweight="bold", color=PALETTE["navy"], pad=10)
    style_ax(ax2)

    fig.suptitle("招聘渠道 ROI 复盘：内推高留存高绩效且周期最短，社招平台有效留存成本达内推 2.3 倍", fontsize=13, fontweight="bold", color=PALETTE["navy"], y=0.98)
    plt.tight_layout(rect=[0, 0, 1, 0.94])
    plt.savefig(FIG_DIR / "04_recruitment_channel_roi_matrix.png", dpi=180)
    plt.close()


def chart_05_risk_and_breakeven(summary: dict):
    risk_df = pd.DataFrame(summary["risk_tier_summary"])
    be_df = pd.DataFrame(summary["breakeven_retention_matrix"]["scenarios"])
    p0_cnt = summary["breakeven_retention_matrix"]["p0_active_headcount"]

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(14, 5.5))
    fig.patch.set_facecolor(PALETTE["bg"])

    # 左图：风险分层区分度验证
    colors = [PALETTE["red"], PALETTE["amber"], PALETTE["teal"]]
    bars = ax1.bar(risk_df["risk_tier"], risk_df["hist_attr_rate_pct"], color=colors, width=0.5, alpha=0.9)
    for bar, (_, r) in zip(bars, risk_df.iterrows()):
        v = bar.get_height()
        ax1.text(
            bar.get_x() + bar.get_width() / 2, v + 1.0,
            f"历史离职率 {v:.2f}%\n当前在职 {int(r['active_cnt'])} 人\n(含高绩效 {int(r['active_high_perf_cnt'])} 人)",
            ha="center", va="bottom", fontsize=9, fontweight="bold", color="#1E293B"
        )
    ax1.set_ylim(0, 45)
    ax1.set_ylabel("历史离职率 (%)", fontsize=10)
    ax1.set_title("可解释风险分层验证（P0 离职率达稳定组 3.14 倍，p=8.53e-22）", fontsize=11, fontweight="bold", color=PALETTE["navy"], pad=10)
    style_ax(ax1)

    # 右图：Break-even 留才盈亏平衡曲线
    for m, col, label in [(3, PALETTE["amber"], "保守口径：替换成本 = 3个月月薪"), (6, PALETTE["teal"], "中性口径：替换成本 = 6个月月薪")]:
        sub = be_df[be_df["replace_cost_months"] == m]
        ax2.plot(sub["intervention_cost_per_hc"], sub["breakeven_save_rate_pct"], marker="o", linewidth=2.4, markersize=7, color=col, label=label)
        for _, r in sub.iterrows():
            ax2.text(r["intervention_cost_per_hc"], r["breakeven_save_rate_pct"] + 0.9,
                     f"{r['breakeven_save_rate_pct']:.1f}%\n({r['breakeven_saved_hc']:.1f}人)",
                     ha="center", va="bottom", fontsize=8.8, color=col, fontweight="bold")

    ax2.set_ylim(0, 29)
    ax2.set_xlabel("对 P0 高危人群的人均留才干预投入（货币单位/年）", fontsize=10)
    ax2.set_ylabel("盈亏平衡最低挽留率 (%)", fontsize=10)
    ax2.set_title(f"对当前在职 {p0_cnt} 名 P0 高危人群的 Break-even 盈亏平衡门槛", fontsize=11, fontweight="bold", color=PALETTE["navy"], pad=10)
    ax2.legend(loc="upper left", frameon=True, facecolor="white")
    style_ax(ax2)

    fig.suptitle("业务闭环落地：圈定 219 名在职 P0 高危人群（含 33 名高绩效），以盈亏平衡线约束留才预算", fontsize=13, fontweight="bold", color=PALETTE["navy"], y=0.98)
    plt.tight_layout(rect=[0, 0, 1, 0.94])
    plt.savefig(FIG_DIR / "05_risk_tier_and_breakeven_curve.png", dpi=180)
    plt.close()


def generate_html_dashboard(summary: dict):
    summary_json = json.dumps(summary, ensure_ascii=False)
    html = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>HR 数据治理与组织效能运营看板</title>
  <script src="https://cdn.jsdelivr.net/npm/echarts@5.5.0/dist/echarts.min.js" onerror="this.onerror=null;this.src='https://cdn.staticfile.net/echarts/5.5.0/echarts.min.js'"></script>
  <style>
    :root {{
      --navy: #0F172A; --primary: #1E3A8A; --accent: #0D9488;
      --danger: #DC2626; --amber: #D97706; --bg: #F8FAFC; --card: #FFFFFF; --border: #E2E8F0;
    }}
    * {{ box-sizing: border-box; margin: 0; padding: 0; font-family: "Microsoft YaHei", -apple-system, BlinkMacSystemFont, sans-serif; }}
    body {{ background: var(--bg); color: #1E293B; line-height: 1.5; }}
    header {{ background: linear-gradient(135deg, #0F172A 0%, #1E3A5F 100%); color: #fff; padding: 22px 32px; display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 12px; }}
    header h1 {{ font-size: 22px; font-weight: 700; letter-spacing: 0.5px; }}
    header p {{ font-size: 13px; color: #CBD5E1; margin-top: 4px; }}
    .tabs {{ display: flex; gap: 8px; background: rgba(255,255,255,0.1); padding: 5px; border-radius: 10px; }}
    .tab-btn {{ border: none; background: transparent; color: #CBD5E1; padding: 8px 16px; border-radius: 7px; cursor: pointer; font-size: 13px; font-weight: 600; transition: all 0.2s; }}
    .tab-btn.active {{ background: #FFFFFF; color: var(--navy); box-shadow: 0 2px 6px rgba(0,0,0,0.15); }}
    main {{ max-width: 1380px; margin: 24px auto; padding: 0 24px 40px; }}
    .kpi-grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(210px, 1fr)); gap: 16px; margin-bottom: 22px; }}
    .kpi-card {{ background: var(--card); border: 1px solid var(--border); border-radius: 12px; padding: 18px 20px; box-shadow: 0 1px 3px rgba(15,23,42,0.04); }}
    .kpi-label {{ font-size: 12px; color: #64748B; font-weight: 600; }}
    .kpi-val {{ font-size: 28px; font-weight: 700; color: var(--navy); margin: 6px 0 4px; }}
    .kpi-sub {{ font-size: 12px; color: #475569; }}
    .badge-red {{ color: var(--danger); font-weight: 700; }}
    .badge-teal {{ color: var(--accent); font-weight: 700; }}
    .panel {{ display: none; }}
    .panel.active {{ display: block; }}
    .grid-2 {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(520px, 1fr)); gap: 20px; margin-bottom: 20px; }}
    .card {{ background: var(--card); border: 1px solid var(--border); border-radius: 12px; padding: 20px; box-shadow: 0 1px 3px rgba(15,23,42,0.04); }}
    .card h3 {{ font-size: 15px; color: var(--navy); margin-bottom: 12px; border-left: 4px solid var(--accent); padding-left: 10px; }}
    .chart-box {{ width: 100%; height: 340px; }}
    table {{ width: 100%; border-collapse: collapse; font-size: 13px; margin-top: 8px; }}
    th, td {{ padding: 9px 10px; text-align: left; border-bottom: 1px solid #E2E8F0; }}
    th {{ background: #F1F5F9; color: #334155; font-weight: 700; }}
    .tag {{ display: inline-block; padding: 2px 8px; border-radius: 999px; font-size: 11px; font-weight: 700; }}
    .tag-p0 {{ background: #FEE2E2; color: #B91C1C; }}
    .tag-p1 {{ background: #FEF3C7; color: #B45309; }}
    .tag-p2 {{ background: #DBEAFE; color: #1D4ED8; }}
    .sim-box {{ background: #F8FAFC; border: 1px dashed #94A3B8; border-radius: 10px; padding: 18px; }}
    .slider-row {{ margin-bottom: 14px; }}
    .slider-row label {{ display: flex; justify-content: space-between; font-size: 13px; font-weight: 600; margin-bottom: 6px; }}
    input[type=range] {{ width: 100%; accent-color: var(--accent); }}
    .sim-res {{ display: grid; grid-template-columns: repeat(3, 1fr); gap: 12px; margin-top: 14px; }}
    .sim-metric {{ background: #fff; border: 1px solid #E2E8F0; border-radius: 8px; padding: 12px; text-align: center; }}
    .sim-metric .v {{ font-size: 22px; font-weight: 700; color: var(--primary); }}
    .sim-metric .l {{ font-size: 12px; color: #64748B; }}
    footer {{ text-align: center; font-size: 12px; color: #94A3B8; padding: 16px; }}
  </style>
</head>
<body>
<header>
  <div>
    <h1>企业人力资源数据治理与组织效能运营看板</h1>
    <p>People Analytics & Data Governance · 基于 DuckDB 治理集市与 1,470 名员工全链路实测数据</p>
  </div>
  <div class="tabs">
    <button class="tab-btn active" onclick="switchTab('gov', this)">1. 数据治理与质量监控</button>
    <button class="tab-btn" onclick="switchTab('ops', this)">2. 组织效能与流失归因</button>
    <button class="tab-btn" onclick="switchTab('roi', this)">3. 招聘 ROI 与留才模拟器</button>
  </div>
</header>

<main>
  <div class="kpi-grid">
    <div class="kpi-card">
      <div class="kpi-label">数据质量加权健康分</div>
      <div class="kpi-val" id="kpi-dq">-</div>
      <div class="kpi-sub">治理前 <span id="kpi-dq-before">-</span> → 治理后 <span class="badge-teal">P0 缺陷清零</span></div>
    </div>
    <div class="kpi-card">
      <div class="kpi-label">检出幽灵员工考勤 (P0)</div>
      <div class="kpi-val badge-red" id="kpi-ghost">-</div>
      <div class="kpi-sub">已离职但仍在当月 OA 打卡，已自动隔离</div>
    </div>
    <div class="kpi-card">
      <div class="kpi-label">全公司整体离职率</div>
      <div class="kpi-val" id="kpi-attr">-</div>
      <div class="kpi-sub">有效样本 <span id="kpi-total">-</span> 人（在职 <span id="kpi-active">-</span> 人）</div>
    </div>
    <div class="kpi-card">
      <div class="kpi-label">加班×无期权离职率</div>
      <div class="kpi-val badge-red">45.05%</div>
      <div class="kpi-sub">是不加班且有期权组 (6.28%) 的 <b>7.2 倍</b></div>
    </div>
    <div class="kpi-card">
      <div class="kpi-label">当前在职 P0 高危人群</div>
      <div class="kpi-val" style="color:var(--amber)" id="kpi-p0">-</div>
      <div class="kpi-sub">含 <b class="badge-red">33 名</b>高绩效核心骨干需优先访谈</div>
    </div>
  </div>

  <!-- Tab 1: 数据治理 -->
  <div id="tab-gov" class="panel active">
    <div class="grid-2">
      <div class="card">
        <h3>10 条 DQC 规则治理前/后通过率对比</h3>
        <div id="chart-dqc" class="chart-box"></div>
      </div>
      <div class="card">
        <h3>部门主数据碎片化诊断（11 种脏写法 → 3 个标准域）</h3>
        <div id="chart-dept-dirty" class="chart-box"></div>
      </div>
    </div>
    <div class="card">
      <h3>5 维数据质量检核明细与责任人 SLA 台账</h3>
      <table id="tbl-dqc">
        <thead>
          <tr><th>规则ID</th><th>质量维度</th><th>级别</th><th>SLA</th><th>源表</th><th>检核规则说明</th><th>责任团队</th><th>缺陷行数</th><th>治理前</th><th>治理后</th></tr>
        </thead>
        <tbody></tbody>
      </table>
    </div>
  </div>

  <!-- Tab 2: 组织效能与流失归因 -->
  <div id="tab-ops" class="panel">
    <div class="grid-2">
      <div class="card">
        <h3>核心归因：加班 × 股票期权 2×2 交互离职率</h3>
        <div id="chart-ot-stock" class="chart-box"></div>
      </div>
      <div class="card">
        <h3>司龄生命周期离职断崖曲线</h3>
        <div id="chart-tenure" class="chart-box"></div>
      </div>
    </div>
    <div class="grid-2">
      <div class="card">
        <h3>岗位离职率排行（一线销售代表 39.76% 显著预警）</h3>
        <div id="chart-role" class="chart-box"></div>
      </div>
      <div class="card">
        <h3>部门组织健康度与人效汇总</h3>
        <table id="tbl-dept">
          <thead>
            <tr><th>标准部门</th><th>编制HC</th><th>在职人数</th><th>HC使用率</th><th>离职率</th><th>加班率</th><th>人均产值(万)</th><th>高绩效留存</th></tr>
          </thead>
          <tbody></tbody>
        </table>
      </div>
    </div>
  </div>

  <!-- Tab 3: 招聘 ROI 与留才 Break-even 模拟器 -->
  <div id="tab-roi" class="panel">
    <div class="grid-2">
      <div class="card">
        <h3>招聘渠道表面成本 vs 有效留存单人成本</h3>
        <div id="chart-channel" class="chart-box"></div>
      </div>
      <div class="card">
        <h3>P0 在职高危人群（219人）留才干预 Break-even 模拟器</h3>
        <div class="sim-box">
          <div class="slider-row">
            <label><span>人均年留才干预投入（调休/补贴/培训）</span><span id="lbl-cost">2,000 元/人</span></label>
            <input type="range" id="sl-cost" min="500" max="6000" step="250" value="2000" oninput="updateSim()" />
          </div>
          <div class="slider-row">
            <label><span>离职替换成本倍数（折合月薪月数，行业通常 3~6 个月）</span><span id="lbl-months">4.5 个月</span></label>
            <input type="range" id="sl-months" min="2" max="9" step="0.5" value="4.5" oninput="updateSim()" />
          </div>
          <div class="sim-res">
            <div class="sim-metric"><div class="v" id="sim-budget">-</div><div class="l">总留才干预预算</div></div>
            <div class="sim-metric"><div class="v" id="sim-people">-</div><div class="l">盈亏平衡需多留人数</div></div>
            <div class="sim-metric"><div class="v" id="sim-rate">-</div><div class="l">最低挽留率门槛</div></div>
          </div>
          <p style="font-size:12px;color:#475569;margin-top:14px;">
            说明：基于当前在职 <b>219 名 P0 高危员工</b>（平均月薪 <b>7,077</b>，其中 33 名为高绩效骨干）测算。
            当实际挽留率高于上述门槛时，留才干预即为净正收益。建议优先对 33 名高绩效 P0 员工实施定向保留。
          </p>
        </div>
      </div>
    </div>
  </div>
</main>

<footer>HR People Analytics & Data Governance Portfolio · Data verified from DuckDB Pipeline</footer>

<script>
const DATA = {summary_json};
const charts = {{}};

document.getElementById('kpi-dq').textContent = DATA.data_governance_dqc.weighted_score_after;
document.getElementById('kpi-dq-before').textContent = DATA.data_governance_dqc.weighted_score_before;
document.getElementById('kpi-ghost').textContent = DATA.data_governance_dqc.ghost_attendance_count + ' 人';
document.getElementById('kpi-attr').textContent = DATA.dataset_overview.overall_attrition_rate_pct + '%';
document.getElementById('kpi-total').textContent = DATA.dataset_overview.clean_employees;
document.getElementById('kpi-active').textContent = DATA.dataset_overview.active_employees;
document.getElementById('kpi-p0').textContent = DATA.breakeven_retention_matrix.p0_active_headcount + ' 人';

// 渲染 DQC 明细表
const dqcTbody = document.querySelector('#tbl-dqc tbody');
DATA.data_governance_dqc.rules.forEach(r => {{
  const cls = r.severity === 'P0' ? 'tag-p0' : (r.severity === 'P1' ? 'tag-p1' : 'tag-p2');
  dqcTbody.innerHTML += `<tr>
    <td><b>${{r.rule_id}}</b></td><td>${{r.dimension}}</td>
    <td><span class="tag ${{cls}}">${{r.severity}}</span></td><td>${{r.sla_hours}}h</td>
    <td><code>${{r.table_name}}</code></td><td>${{r.rule_desc}}</td><td>${{r.data_owner}}</td>
    <td><b>${{Math.round(r.failed_rows)}}</b></td><td>${{r.pass_rate}}%</td><td style="color:#0D9488;font-weight:700">${{r.post_pass_rate}}%</td>
  </tr>`;
}});

// 渲染部门健康度表
const deptTbody = document.querySelector('#tbl-dept tbody');
DATA.org_health_by_dept.forEach(d => {{
  deptTbody.innerHTML += `<tr>
    <td><b>${{d.dept_name_cn}}</b></td><td>${{d.budget_hc}}</td><td>${{d.active_headcount}}</td>
    <td>${{d.hc_utilization_pct}}%</td><td style="color:${{d.attrition_rate_pct>18?'#DC2626':'#1E293B'}};font-weight:700">${{d.attrition_rate_pct}}%</td>
    <td>${{d.overtime_pct}}%</td><td>${{d.revenue_per_active_hc_wan > 0 ? d.revenue_per_active_hc_wan : '职能部门'}}</td>
    <td>${{d.high_perf_retention_pct}}%</td>
  </tr>`;
}});

function initGovCharts() {{
  if (!charts.dqc) {{
    charts.dqc = echarts.init(document.getElementById('chart-dqc'));
    const rules = DATA.data_governance_dqc.rules;
    charts.dqc.setOption({{
      tooltip: {{ trigger: 'axis', axisPointer: {{ type: 'shadow' }} }},
      legend: {{ bottom: 0 }},
      grid: {{ left: 65, right: 20, top: 20, bottom: 45 }},
      xAxis: {{ type: 'value', min: 90, max: 100 }},
      yAxis: {{ type: 'category', data: rules.map(r => r.rule_id) }},
      series: [
        {{ name: '治理前(%)', type: 'bar', data: rules.map(r => r.pass_rate), itemStyle: {{ color: '#D97706' }} }},
        {{ name: '治理后(%)', type: 'bar', data: rules.map(r => r.post_pass_rate), itemStyle: {{ color: '#0D9488' }} }}
      ]
    }});
  }}
  if (!charts.deptDirty) {{
    charts.deptDirty = echarts.init(document.getElementById('chart-dept-dirty'));
    const frag = DATA.data_governance_dqc.raw_dept_fragmentation;
    charts.deptDirty.setOption({{
      tooltip: {{ trigger: 'axis' }},
      grid: {{ left: 155, right: 25, top: 15, bottom: 30 }},
      xAxis: {{ type: 'value' }},
      yAxis: {{ type: 'category', inverse: true, data: frag.map(f => f.raw_dept) }},
      series: [{{
        type: 'bar', data: frag.map(f => ({{
          value: f.cnt,
          itemStyle: {{ color: ['Research & Development','Sales','Human Resources'].includes(f.raw_dept) ? '#1E3A5F' : '#DC2626' }}
        }})),
        label: {{ show: true, position: 'right' }}
      }}]
    }});
  }}
}}

function initOpsCharts() {{
  if (!charts.otStock) {{
    charts.otStock = echarts.init(document.getElementById('chart-ot-stock'));
    const m = DATA.overtime_x_stock_matrix;
    const getVal = (ot, sg) => m.find(x => x.overtime_flag === ot && x.stock_group === sg).attr_rate_pct;
    charts.otStock.setOption({{
      tooltip: {{ trigger: 'axis' }},
      legend: {{ bottom: 0 }},
      xAxis: {{ type: 'category', data: ['不加班 (No)', '经常加班 (Yes)'] }},
      yAxis: {{ type: 'value', axisLabel: {{ formatter: '{{value}}%' }} }},
      series: [
        {{ name: '无期权(Level 0)', type: 'bar', data: [getVal('No','无期权(Level 0)'), getVal('Yes','无期权(Level 0)')], itemStyle: {{ color: '#DC2626' }}, label: {{ show: true, position: 'top', formatter: '{{c}}%' }} }},
        {{ name: '有期权(Level 1-3)', type: 'bar', data: [getVal('No','有期权(Level 1-3)'), getVal('Yes','有期权(Level 1-3)')], itemStyle: {{ color: '#0D9488' }}, label: {{ show: true, position: 'top', formatter: '{{c}}%' }} }}
      ]
    }});
  }}
  if (!charts.tenure) {{
    charts.tenure = echarts.init(document.getElementById('chart-tenure'));
    const t = DATA.attrition_by_tenure;
    charts.tenure.setOption({{
      tooltip: {{ trigger: 'axis' }},
      xAxis: {{ type: 'category', data: t.map(x => x.tenure_band) }},
      yAxis: {{ type: 'value', axisLabel: {{ formatter: '{{value}}%' }} }},
      series: [
        {{ type: 'bar', data: t.map(x => x.attr_rate_pct), itemStyle: {{ color: '#2E75B6' }}, barWidth: '45%', label: {{ show: true, position: 'top', formatter: '{{c}}%' }} }},
        {{ type: 'line', data: t.map(x => x.attr_rate_pct), itemStyle: {{ color: '#DC2626' }}, smooth: true }}
      ]
    }});
  }}
  if (!charts.role) {{
    charts.role = echarts.init(document.getElementById('chart-role'));
    const r = DATA.attrition_by_role;
    charts.role.setOption({{
      tooltip: {{ trigger: 'axis' }},
      grid: {{ left: 170, right: 35, top: 15, bottom: 30 }},
      xAxis: {{ type: 'value', axisLabel: {{ formatter: '{{value}}%' }} }},
      yAxis: {{ type: 'category', inverse: true, data: r.map(x => x.job_role === 'Manager' ? `Manager(${{x.dept_name_cn.slice(0,2)}})` : x.job_role) }},
      series: [{{
        type: 'bar',
        data: r.map(x => ({{ value: x.attr_rate_pct, itemStyle: {{ color: x.attr_rate_pct >= 20 ? '#DC2626' : '#64748B' }} }})),
        label: {{ show: true, position: 'right', formatter: '{{c}}%' }}
      }}]
    }});
  }}
}}

function initRoiCharts() {{
  if (!charts.channel) {{
    charts.channel = echarts.init(document.getElementById('chart-channel'));
    const c = DATA.channel_roi;
    charts.channel.setOption({{
      tooltip: {{ trigger: 'axis' }},
      legend: {{ bottom: 0 }},
      xAxis: {{ type: 'category', data: c.map(x => x.channel) }},
      yAxis: {{ type: 'value', name: 'CNY' }},
      series: [
        {{ name: '表面单次成本', type: 'bar', data: c.map(x => x.avg_cost_per_hire_cny), itemStyle: {{ color: '#94A3B8' }} }},
        {{ name: '有效留存单人成本', type: 'bar', data: c.map(x => x.effective_retained_cost_cny), itemStyle: {{ color: '#1E3A8A' }} }}
      ]
    }});
  }}
}}

function updateSim() {{
  const cost = Number(document.getElementById('sl-cost').value);
  const months = Number(document.getElementById('sl-months').value);
  const p0Cnt = DATA.breakeven_retention_matrix.p0_active_headcount;
  const avgInc = DATA.breakeven_retention_matrix.p0_avg_monthly_income;
  const budget = cost * p0Cnt;
  const replaceCost = avgInc * months;
  const savedHc = budget / replaceCost;
  const saveRate = (savedHc / p0Cnt) * 100;

  document.getElementById('lbl-cost').textContent = cost.toLocaleString() + ' 元/人';
  document.getElementById('lbl-months').textContent = months.toFixed(1) + ' 个月';
  document.getElementById('sim-budget').textContent = (budget / 10000).toFixed(2) + ' 万';
  document.getElementById('sim-people').textContent = savedHc.toFixed(1) + ' 人';
  document.getElementById('sim-rate').textContent = saveRate.toFixed(2) + '%';
}}

function switchTab(id, btn) {{
  document.querySelectorAll('.panel').forEach(p => p.classList.remove('active'));
  document.querySelectorAll('.tab-btn').forEach(b => b.classList.remove('active'));
  document.getElementById('tab-' + id).classList.add('active');
  btn.classList.add('active');
  setTimeout(() => {{
    if (id === 'gov') initGovCharts();
    if (id === 'ops') initOpsCharts();
    if (id === 'roi') initRoiCharts();
    Object.values(charts).forEach(c => c.resize());
  }}, 50);
}}

initGovCharts();
updateSim();
window.addEventListener('resize', () => Object.values(charts).forEach(c => c.resize()));
</script>
</body>
</html>
"""
    out_path = OUT_DIR / "hr_governance_ops_dashboard.html"
    out_path.write_text(html, encoding="utf-8")
    print(f"[OK] ECharts 单文件交互看板已生成: {out_path}")


def main():
    summary_path = PROC_DIR / "verified_metrics_summary.json"
    summary = json.loads(summary_path.read_text(encoding="utf-8"))

    chart_01_dq_governance(summary)
    chart_02_dept_and_role(summary)
    chart_03_overtime_stock_and_tenure(summary)
    chart_04_channel_roi(summary)
    chart_05_risk_and_breakeven(summary)
    print(f"[OK] 5 张 PNG 业务图表已全部生成至: {FIG_DIR}")

    generate_html_dashboard(summary)


if __name__ == "__main__":
    main()
