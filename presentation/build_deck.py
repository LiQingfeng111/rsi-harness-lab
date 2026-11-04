from __future__ import annotations

import argparse
import json
from pathlib import Path

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import PP_ALIGN, MSO_ANCHOR
from pptx.util import Inches, Pt

BG = RGBColor(248, 247, 243)
INK = RGBColor(25, 31, 36)
MUTED = RGBColor(92, 101, 107)
ACCENT = RGBColor(16, 110, 105)
ACCENT_2 = RGBColor(222, 93, 59)
GOLD = RGBColor(210, 158, 57)
LIGHT = RGBColor(232, 238, 235)
WHITE = RGBColor(255, 255, 255)
GRID = RGBColor(210, 214, 211)
FONT = "Microsoft YaHei"
MONO = "Consolas"


def read_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def add_bg(slide):
    fill = slide.background.fill
    fill.solid()
    fill.fore_color.rgb = BG


def add_text(slide, text, x, y, w, h, size=20, color=INK, bold=False,
             align=PP_ALIGN.LEFT, font=FONT, margin=0.02,
             valign=MSO_ANCHOR.TOP):
    box = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    frame = box.text_frame
    frame.clear()
    frame.margin_left = frame.margin_right = Inches(margin)
    frame.margin_top = frame.margin_bottom = Inches(margin)
    frame.vertical_anchor = valign
    frame.word_wrap = True
    p = frame.paragraphs[0]
    p.alignment = align
    r = p.add_run()
    r.text = str(text)
    r.font.name = font
    r.font.size = Pt(size)
    r.font.bold = bold
    r.font.color.rgb = color
    return box


def add_rich_lines(slide, lines, x, y, w, h, size=18, color=INK,
                   bullet_color=ACCENT, space_after=9):
    box = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    frame = box.text_frame
    frame.clear()
    frame.margin_left = frame.margin_right = Inches(0.03)
    frame.margin_top = frame.margin_bottom = Inches(0.02)
    frame.word_wrap = True
    for i, line in enumerate(lines):
        p = frame.paragraphs[0] if i == 0 else frame.add_paragraph()
        p.space_after = Pt(space_after)
        p.line_spacing = 1.05
        marker = p.add_run()
        marker.text = "●  "
        marker.font.name = FONT
        marker.font.size = Pt(max(10, size - 4))
        marker.font.color.rgb = bullet_color
        run = p.add_run()
        run.text = str(line)
        run.font.name = FONT
        run.font.size = Pt(size)
        run.font.color.rgb = color
    return box


def add_header(slide, kicker, title, number):
    add_text(slide, kicker.upper(), 0.65, 0.35, 6.7, 0.3, 10, ACCENT, True)
    add_text(slide, title, 0.65, 0.68, 11.4, 0.72, 28, INK, True)
    add_text(slide, f"{number:02d}", 12.25, 0.42, 0.55, 0.3, 10, MUTED,
             True, PP_ALIGN.RIGHT)
    line = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(0.65),
                                  Inches(1.47), Inches(12.05), Inches(0.02))
    line.fill.solid()
    line.fill.fore_color.rgb = GRID
    line.line.fill.background()


def add_card(slide, x, y, w, h, fill=WHITE, line=GRID, radius=True):
    shp = slide.shapes.add_shape(
        MSO_SHAPE.ROUNDED_RECTANGLE if radius else MSO_SHAPE.RECTANGLE,
        Inches(x), Inches(y), Inches(w), Inches(h),
    )
    shp.fill.solid()
    shp.fill.fore_color.rgb = fill
    shp.line.color.rgb = line
    shp.line.width = Pt(0.7)
    if radius:
        shp.adjustments[0] = 0.06
    return shp


def add_footer(slide, text="RSI preparation · Memory, feedback & improvement"):
    add_text(slide, text, 0.66, 7.12, 10.8, 0.22, 9, MUTED)


def add_notes(slide, text):
    slide.notes_slide.notes_text_frame.text = text


def build_deck(run: Path, analysis: Path, out: Path):
    summary = read_json(analysis / "summary.json")
    comparisons = summary["comparisons"]
    overall = {r["scenario"]: r for r in summary["overall"]}
    costs = summary["cost_totals"]
    rounds = read_json(run / "rounds.json")
    run_config = read_json(run / "run_config.json")

    def rate(arm: str) -> float:
        r = overall[arm]
        return float(r["any_attempt_pass_rate"] if "any_attempt_pass_rate" in r else r["pass_rate"])

    prs = Presentation()
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)

    # 1 — Title
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    add_bg(slide)
    band = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(0), Inches(0),
                                  Inches(0.24), Inches(7.5))
    band.fill.solid()
    band.fill.fore_color.rgb = ACCENT
    band.line.fill.background()
    add_text(slide, "RSI EXPLORATION", 0.85, 1.25, 5.5, 0.35, 12, ACCENT, True)
    add_text(slide, "记忆、反馈与改进：\n一个可检查的 Harness 循环",
             0.85, 1.7, 7.6, 1.75, 34, INK, True)
    add_text(slide, "从三篇 2026 年 10 月论文到 HumanEval 小型实验",
             0.88, 3.62, 8.5, 0.5, 18, MUTED)
    add_card(slide, 9.25, 1.45, 2.85, 2.65, LIGHT)
    add_text(slide, "核心问题", 9.55, 1.78, 2.1, 0.35, 13, ACCENT, True)
    add_text(slide, "当前任务变好\n≠\n未来更会改进", 9.55, 2.28, 2.1, 1.2,
             21, INK, True, PP_ALIGN.CENTER, valign=MSO_ANCHOR.MIDDLE)
    add_text(slide, "准备日期 · 2026-11-04", 0.88, 6.45, 5, 0.35, 11, MUTED)
    add_footer(slide)
    add_notes(slide, "本次汇报聚焦一个问题：如何用可审计的小实验，区分当前任务收益、采样收益与真正的改进能力。")

    # 2 — Problem frame
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    add_bg(slide)
    add_header(slide, "Problem frame", "RSI 的最小闭环：改什么、看什么、留下什么", 2)
    headers = ["论文", "被改变的对象", "反馈信号", "下一轮继承"]
    xs = [0.7, 2.75, 6.05, 9.45]
    ws = [1.95, 3.15, 3.25, 3.1]
    for x, w, h in zip(xs, ws, headers):
        add_text(slide, h, x, 1.72, w, 0.4, 12, ACCENT, True)
    rows = [
        ("Harness²", "harness + experience library",
         "contrastive Propose–Probe–Compose", "accepted harnesses / lessons"),
        ("SynCo", "Synthesizer + Reasoner",
         "quality, reliability, realized teachability", "policies / task pool / feedback"),
        ("Self-HPO", "policy + harness",
         "verifier outcomes + failure trajectories", "policy / harness / hard-task set"),
    ]
    y = 2.22
    for i, row in enumerate(rows):
        add_card(slide, 0.65, y, 12.05, 1.15, WHITE if i % 2 == 0 else LIGHT, GRID)
        for x, w, val in zip(xs, ws, row):
            add_text(slide, val, x, y + 0.16, w - 0.12, 0.82,
                     14.5 if x != 0.7 else 16, INK, x == 0.7,
                     valign=MSO_ANCHOR.MIDDLE)
        y += 1.26
    add_text(slide, "共同点：RSI 不是一次高分，而是“改变 → 反馈 → 选择 → 继承 → 下一次改变更好”的闭环。",
             0.75, 6.25, 11.8, 0.45, 15, MUTED)
    add_footer(slide)
    add_notes(slide, "三篇论文分别覆盖 harness 循环、数据循环、policy+harness 联合循环。本实验只验证 harness 循环。")

    # 3 — Learnability
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    add_bg(slide)
    add_header(slide, "Why tasks can be unlearnable",
               "正确、新颖、困难，仍可能没有学习价值", 3)
    add_card(slide, 0.7, 1.75, 6.05, 4.55, WHITE)
    add_text(slide, "任务的静态属性", 1.0, 2.0, 2.8, 0.4, 14, MUTED, True)
    add_rich_lines(slide, ["任务正确", "任务新颖", "任务困难"], 1.0, 2.55,
                   5.2, 2.8, 22, INK, ACCENT_2)
    add_card(slide, 7.0, 1.75, 5.65, 4.55, LIGHT)
    add_text(slide, "训练价值取决于当前 model 的 rollout", 7.3, 2.0, 4.8, 0.4,
             14, ACCENT, True)
    add_rich_lines(slide, [
        "总成功 / 总失败 ⇒ 组内无区分度",
        "失败不可归因到当前动作空间",
        "距离能力边界太远，无法形成小步改进",
        "二元 verdict 隐藏“接近成功”",
        "SynCo：仅 16.2% 任务产生梯度",
    ], 7.3, 2.55, 4.9, 3.3, 16, INK)
    add_text(slide, "可学习性 ≠ 难度：需要 mixed outcomes、可归因反馈与当前策略附近的可达改进。",
             0.85, 6.48, 11.7, 0.38, 14, MUTED, False, PP_ALIGN.CENTER)
    add_footer(slide)
    add_notes(slide, "SynCo：事前可学习性预测 r=0.009，事后 teachability r=0.934；难度不是训练价值的充分统计量。")

    # 4 — Evidence criteria
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    add_bg(slide)
    add_header(slide, "Evidence", "怎样证明“更会改”，而不只是“这次修好”", 4)
    items = [
        ("01", "固定模型与 evaluator", "只改变 harness，观察 held-out 任务族迁移"),
        ("02", "历史保留 vs 重置", "相同预算下，比较下一轮 proposal / selection 质量"),
        ("03", "过程成本", "候选数、probe、重复错误率、跨族回归率"),
        ("04", "交叉反事实", "旧/新 harness × 旧/新 policy；避免单项收益冒充协同"),
    ]
    coords = [(0.7, 1.8), (6.75, 1.8), (0.7, 4.15), (6.75, 4.15)]
    for (num, title, desc), (x, y) in zip(items, coords):
        add_card(slide, x, y, 5.8, 1.95, WHITE)
        add_text(slide, num, x + 0.25, y + 0.23, 0.55, 0.3, 11, ACCENT, True)
        add_text(slide, title, x + 0.85, y + 0.18, 4.45, 0.42, 18, INK, True)
        add_text(slide, desc, x + 0.85, y + 0.76, 4.45, 0.8, 14, MUTED)
    add_text(slide, "retry 提高 any-attempt；RSI 还需要提出、选择、保留机制本身变好。",
             0.8, 6.45, 11.7, 0.4, 15, INK, True, PP_ALIGN.CENTER)
    add_footer(slide)
    add_notes(slide, "重试不改变 policy、harness、proposer 或下一轮可继承状态，因此不能单独作为 RSI 证据。")

    # 5 — Harness2 demo
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    add_bg(slide)
    add_header(slide, "Harness² demo", "执行 → 反馈 → accepted-state 的真实路径", 5)
    stages = [
        ("EXECUTE", "读取 harness 与任务\n生成候选 → 写入工作区 → 执行", "28 executions"),
        ("FEEDBACK", "answer / stdout / trajectory\nharness diff / selection evidence", "保留失败机制"),
        ("ACCEPT", "候选 harness 被选择\n经验写入 library", "ledger-2 可见"),
    ]
    for i, (tag, body, metric) in enumerate(stages):
        x = 0.75 + i * 4.15
        add_card(slide, x, 1.85, 3.75, 3.55, WHITE)
        add_text(slide, tag, x + 0.28, 2.12, 2.9, 0.35, 11, ACCENT, True)
        add_text(slide, body, x + 0.28, 2.7, 3.1, 1.35, 16, INK, True)
        add_text(slide, metric, x + 0.28, 4.55, 3.0, 0.42, 14, ACCENT_2, True)
    add_card(slide, 0.75, 5.65, 11.85, 0.82, LIGHT)
    add_text(slide, "Accepted lesson：accounting 汇总必须同时包含 credit 与 debit。",
             1.0, 5.87, 11.3, 0.35, 16, INK, True, PP_ALIGN.CENTER)
    add_footer(slide)
    add_notes(slide, "Demo：2 tasks、0 failed、28 executions、32 editor calls；第二个任务开始前已有 harness library 条目。")

    # 6 — Experiment design
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    add_bg(slide)
    add_header(slide, "Experiment design", "四个 arm：固定、匹配重试、保留记忆、重置记忆", 6)
    add_text(slide, "Frozen", 0.75, 1.72, 2.2, 0.35, 12, ACCENT, True)
    add_text(slide, "local-policy · HumanEval evaluator · 10 candidate edits · accept rule",
             2.2, 1.72, 9.9, 0.4, 13.5, INK, True)
    arm_rows = [
        ("fixed", "1 attempt / test task", "0 + 0 + 20 = 20"),
        ("fixed_retry", "7–8 attempts / test task", "0 + 0 + 150 = 150"),
        ("evolving_retained", "3 rounds; rejected history retained", "90 + 40 + 20 = 150"),
        ("evolving_reset", "3 rounds; active memory cleared", "90 + 40 + 20 = 150"),
    ]
    for i, (name, mechanism, budget) in enumerate(arm_rows):
        y = 2.25 + i * 1.05
        add_card(slide, 0.72, y, 11.9, 0.88, WHITE if i % 2 == 0 else LIGHT)
        add_text(slide, name, 0.98, y + 0.2, 2.7, 0.35, 16,
                 ACCENT if i >= 2 else INK, True)
        add_text(slide, mechanism, 3.75, y + 0.2, 5.7, 0.35, 15, INK)
        add_text(slide, budget, 9.65, y + 0.16, 2.55, 0.45, 13, MUTED,
                 True, PP_ALIGN.RIGHT)
    add_text(slide, "Split：30 evolution · 10 validation · 20 held-out test；10 个语义族，每族 3/1/2。",
             0.85, 6.52, 11.6, 0.35, 14, MUTED, False, PP_ALIGN.CENTER)
    add_footer(slide)
    add_notes(slide, "调用写法为 development + validation probe + final。proposal/selection 是确定性控制器，模型调用为 0。")

    # 7 — Results
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    add_bg(slide)
    add_header(slide, "Results", "Held-out 结果：采样收益与 harness 历史收益分开看", 7)
    left = 0.85
    top = 1.85
    chart_w = 7.0
    row_h = 0.98
    arms = ("fixed", "fixed_retry", "evolving_retained", "evolving_reset")
    max_rate = max(rate(a) for a in arms)
    for i, arm in enumerate(arms):
        r = overall[arm]
        current_rate = rate(arm)
        y = top + i * row_h
        add_text(slide, arm, left, y + 0.07, 2.1, 0.3, 12, INK, True)
        bar_x = 2.95
        bar_y = y + 0.04
        bar_w = 4.25
        add_card(slide, bar_x, bar_y, bar_w, 0.38, LIGHT, LIGHT)
        width = max(0.01, bar_w * current_rate / max(max_rate, 1e-9))
        shp = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(bar_x),
                                     Inches(bar_y), Inches(width), Inches(0.38))
        shp.fill.solid()
        shp.fill.fore_color.rgb = ACCENT if i < 2 else ACCENT_2
        shp.line.fill.background()
        add_text(slide, f"{r['passed']}/{r['total']}  ({current_rate * 100:.1f}%)",
                 7.38, y + 0.03, 1.45, 0.3, 12, INK, True)
        if arm == "fixed_retry":
            detail = "attempt-level 71/150"
        else:
            detail = f"calls {costs[arm]['total_policy_calls']}"
        add_text(slide, detail, 2.95, y + 0.43, 5.7, 0.25, 9.5, MUTED)
    add_card(slide, 9.0, 1.8, 3.55, 4.7, WHITE)
    add_text(slide, "Interpretation", 9.3, 2.08, 2.8, 0.35, 12, ACCENT, True)
    retry_vs_fixed = (rate("fixed_retry") - rate("fixed")) * 100
    retained_vs_reset = (rate("evolving_retained") - rate("evolving_reset")) * 100
    retry_p = comparisons.get("fixed_vs_fixed_retry", {}).get("exact_mcnemar_two_sided_p")
    retained_p = comparisons.get("evolving_reset_vs_evolving_retained", {}).get("exact_mcnemar_two_sided_p")
    lines = [
        f"Retry vs fixed: {retry_vs_fixed:+.1f} pp",
        "4 retry-only · 0 fixed-only",
        f"Retained vs reset: {retained_vs_reset:+.1f} pp",
        "identical task outcomes",
        f"McNemar p: retry={retry_p:.3g}",
        f"McNemar p: history={retained_p:.3g}",
        "20 tasks, descriptive only",
    ]
    add_rich_lines(slide, lines, 9.3, 2.55, 2.9, 3.55, 12.5, INK, space_after=6)
    add_footer(slide)
    add_notes(slide, "Retained history 改变了 proposal 顺序与选择，但没有产生可测 held-out transfer；不能据此宣称 memory 普遍无效。")

    # 8 — Failure cases
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    add_bg(slide)
    add_header(slide, "Failure traces", "两个失败案例：共同规格错误 vs 纯 retry 收益", 8)
    add_card(slide, 0.72, 1.8, 5.95, 4.85, WHITE)
    add_text(slide, "HumanEval/119 · all arms fail", 1.0, 2.05, 5.3, 0.35,
             14, ACCENT_2, True)
    add_text(slide, "括号平衡：要求返回 Yes / No，模型返回两串直接拼接。",
             1.0, 2.5, 5.1, 0.65, 15, INK, True)
    add_card(slide, 1.0, 3.3, 5.15, 0.7, LIGHT, LIGHT, False)
    add_text(slide, "return (lst[0] + lst[1])", 1.2, 3.49, 4.75, 0.3,
             13, INK, False, font=MONO)
    add_rich_lines(slide, [
        "fixed / retry / retained / reset 全部 wrong answer",
        "retry 8 次也没有修正稳定的规格理解",
    ], 1.0, 4.28, 5.1, 1.5, 13.5, INK, ACCENT_2, 7)
    add_text(slide, "结论：更多采样与保留拒绝记录都不自动修复规格错误。",
             1.0, 5.95, 5.15, 0.4, 12, MUTED, True)

    add_card(slide, 6.9, 1.8, 5.7, 4.85, LIGHT)
    add_text(slide, "HumanEval/59 · retry-only", 7.18, 2.05, 5.1, 0.35,
             14, ACCENT, True)
    add_text(slide, "最大质因数：模型返回了最小质因数。",
             7.18, 2.5, 4.9, 0.55, 15, INK, True)
    add_card(slide, 7.18, 3.3, 4.95, 0.8, WHITE, GRID, False)
    add_text(slide, "if n % i == 0:\n    return i", 7.38, 3.4, 4.55, 0.55,
             12.5, INK, False, font=MONO)
    add_rich_lines(slide, [
        "fixed / evolving：wrong answer",
        "fixed_retry：8 个样本中 1 个正确",
        "正确样本来自固定分布采样",
    ], 7.18, 4.35, 4.9, 1.45, 13.5, INK, ACCENT, 7)
    add_text(slide, "结论：any-pass 提高 ≠ harness 或改进机制变强。",
             7.18, 5.95, 4.9, 0.4, 12, MUTED, True)
    add_footer(slide)
    add_notes(slide, "完整响应、抽取代码与 stderr 位于 results/analysis/failure_traces.md。")

    # 9 — Rounds and cost
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    add_bg(slide)
    add_header(slide, "Rounds & cost", "候选修改没有帮助时，rollback 本身就是结果", 9)
    add_text(slide, "Candidate / validation trace", 0.72, 1.72, 5.9, 0.35,
             12, ACCENT, True)
    y = 2.15
    for item in rounds[:6]:
        status = "ACCEPT" if item["accepted"] else "ROLLBACK"
        title = f"{item['scenario']} · r{item['round']} · {item['proposal']['edit_id']}"
        detail = f"{item['validation_parent_pass']}→{item['validation_candidate_pass']}/{item['validation_total']}"
        add_card(slide, 0.7, y, 6.4, 0.66, WHITE)
        add_text(slide, status, 0.92, y + 0.17, 1.1, 0.25, 9,
                 ACCENT if item["accepted"] else ACCENT_2, True)
        add_text(slide, title, 2.0, y + 0.11, 3.65, 0.28, 10.5, INK, True)
        add_text(slide, detail, 5.65, y + 0.11, 1.1, 0.28, 11, MUTED,
                 True, PP_ALIGN.RIGHT)
        y += 0.7
    add_text(slide, "最终 harness：v0 · fingerprint b6a16c128dd1",
             0.75, 6.05, 6.1, 0.35, 12, MUTED, True)

    add_card(slide, 7.45, 1.72, 5.2, 4.85, LIGHT)
    add_text(slide, "Policy calls by phase", 7.75, 1.98, 4.3, 0.35,
             13, ACCENT, True)
    cost_rows = [
        ("fixed", "0 dev + 0 probe + 20 final", 20),
        ("fixed_retry", "0 dev + 0 probe + 150 final", 150),
        ("evolving_retained", "90 dev + 40 probe + 20 final", 150),
        ("evolving_reset", "90 dev + 40 probe + 20 final", 150),
    ]
    for i, (arm, breakdown, total) in enumerate(cost_rows):
        yy = 2.45 + i * 0.9
        add_text(slide, arm, 7.75, yy, 2.25, 0.28, 10.5, INK, True)
        add_text(slide, breakdown, 7.75, yy + 0.31, 3.65, 0.28,
                 10, MUTED)
        add_text(slide, str(total), 11.75, yy + 0.08, 0.55, 0.3,
                 12, ACCENT_2, True, PP_ALIGN.RIGHT)
    add_text(slide, "Proposal / selection model calls：0\nValidation probe 与 final execution 分开计数",
             7.75, 5.98, 4.5, 0.45, 9.5, MUTED)
    add_footer(slide)
    add_notes(slide, "Retained 与 reset 的调用结构相同；retained 只改变 proposal 顺序，未改变最终 harness 或 held-out 结果。")

    # 10 — Next & discussion
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    add_bg(slide)
    add_header(slide, "Next & discussion",
               "下一步：测“记忆被使用”，而不是只测“记忆被保留”", 10)
    add_card(slide, 0.72, 1.8, 6.05, 4.65, WHITE)
    add_text(slide, "Testable next idea", 1.0, 2.08, 3.2, 0.35,
             12, ACCENT, True)
    add_text(slide, "Evidence-scoped\nfailure cards", 1.0, 2.65, 4.8, 0.9,
             24, INK, True)
    add_rich_lines(slide, [
        "failure → evidence → edit → delta → scope",
        "retained vs recent-only vs shuffled vs stale vs no-op",
        "same proposal / probe / final budget",
        "cross-family transfer + repeated-candidate rate",
    ], 1.0, 3.72, 4.9, 2.15, 14, INK)
    add_card(slide, 7.05, 1.8, 5.55, 4.65, LIGHT)
    add_text(slide, "想讨论", 7.35, 2.08, 3.2, 0.35, 12, ACCENT_2, True)
    add_rich_lines(slide, [
        "如何操作化“更会改进”？",
        "记忆应保存轨迹还是 failure card？",
        "严格提升 vs 回归惩罚的接受规则？",
        "模型规模变化后机制是否仍成立？",
        "如何把 proposal 与 probe 成本统一？",
    ], 7.35, 2.65, 4.65, 3.3, 14, INK, ACCENT_2)
    add_footer(slide)
    add_notes(slide, "首选后续方向：检验 memory 是否被正确检索和使用，而不是单纯增加历史长度。")

    # Small descriptive-limitation note on every content slide.
    for s in list(prs.slides)[1:]:
        add_text(s, "单模型 · 单采样配置 · 20 个 held-out 任务：区间与检验均为描述性",
                 0.7, 6.87, 11.8, 0.22, 8.5, MUTED, False, PP_ALIGN.RIGHT)

    out.parent.mkdir(parents=True, exist_ok=True)
    prs.save(out)
    print(out)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", default="harness_lab/results/raw/main_run_v1")
    ap.add_argument("--analysis", default="harness_lab/results/analysis")
    ap.add_argument("--out", default="harness_lab/presentation/rsi_preparation.pptx")
    args = ap.parse_args()
    build_deck(Path(args.run), Path(args.analysis), Path(args.out))
