# RSI Harness Lab

一个可检查的小型 harness 自改进实验。目标不是宣称已经实现递归自我改进（RSI），而是把三类收益分开：

1. **current-task gain**：固定策略模型下，当前任务的一次执行通过率提高；
2. **sampling gain**：增加 retry 或 sample 数，提高 task-level any-attempt 通过率；
3. **improvement ability**：后续轮次能提出、验证并保留更有用的 harness 修改，且在未见任务族上迁移。

本实验只覆盖 harness 循环，不训练模型，不修改 HumanEval 评测器，也不把 held-out 测试集用于提出、接受或回滚编辑。数据循环（SynCo）与 policy 更新（Self-HPO）只做论文阅读与比较。

## Reading materials

- Harness2: <https://arxiv.org/abs/2610.14224>
- SynCo: <https://arxiv.org/abs/2610.11345>
- Self-HPO: <https://arxiv.org/abs/2610.22791>

The paper PDFs and upstream Harness2 source are not redistributed. This repository contains the structured reading notes, demo trace, experiment code, logs, and report.

## Environment

- Python 3.11+
- Runtime dependencies: `torch`, `transformers`; development and report dependencies: `pytest`, `python-pptx`
- The recorded run used CPU inference; latency and throughput are hardware-dependent
- The local policy model is anonymized as `local-policy`

Install:

```powershell
python -m pip install -e ".[dev]"
```

Model weights are not included. By default the runner loads:

```text
models/local-policy
```

To use another local checkpoint:

```powershell
$env:RSI_MODEL_PATH = 'D:\models\your-policy'
```

The directory must be loadable by the `transformers` causal-LM implementation used in `harness_lab/model.py`.

## 数据、schema 与固定划分

- 数据文件：`data/HumanEval.jsonl`
- 来源：OpenAI HumanEval
- SHA-256：`32177fed1818b2371df52e3fe41ba8e0695e6428c667dab1afb4e2328e0daf60`
- 每题字段：`task_id`, `prompt`, `canonical_solution`, `test`, `entry_point`
- 评测：把抽取出的候选代码与 `test` 中的 `check(candidate)` 组合到临时 Python 文件执行；计分为 pass/fail，保留 failure signature、stderr、超时与耗时。
- 划分：10 个实验者定义的语义族，每族 6 题，固定按 3/1/2 分为 evolution / validation / held-out test。
- 数量：30 evolution、10 validation、20 held-out test。
- 精确 task IDs 与 family：`results/split_manifest.json`。

held-out test 只在最终四臂比较中使用；proposal 和 acceptance 只读取 evolution/validation。

## Harness² demo

- 仓库：`external/harness2`
- 固定提交：`6868817518876de8fd170c6a8354daca273b6191`
- 为 Windows 路径/命令兼容修复后，demo 测试：`8 passed`
- 运行摘要：2 tasks、0 failed、28 executions、32 editor calls
- 第二任务前已有 1 个 aggregate 与 1 个 sequential harness entry；accepted library lesson 为“accounting 汇总必须同时包含 credit 与 debit”
- 路径与 trace：`reports/harness2_demo_trace.md`

## 四臂实验

| Arm | 机制 | 策略调用结构 |
|---|---|---:|
| `fixed` | v0 harness，每题 1 次最终执行 | 0 development + 0 probe + 20 final = 20 |
| `fixed_retry` | 同 v0 harness，每题 7–8 次最终执行 | 0 development + 0 probe + 150 final = 150 |
| `evolving_retained` | 3 轮 evolution → failure analysis → 1 edit → validation → accept/rollback；保留 accepted/rejected 主动记忆 | 90 development + 40 probe + 20 final = 150 |
| `evolving_reset` | 与 retained 相同，但每轮开始清空主动记忆，仅继承已接受 harness | 90 development + 40 probe + 20 final = 150 |

proposal 与 selection 都由 10 项冻结候选 edit 上的确定性控制器完成，**模型调用数均为 0**。validation probe 与 final execution 单独计数，不混入 proposal 成本。

接受规则：candidate 的 validation pass 数必须严格高于 parent，否则 rollback。

### Held-out 结果

| Arm | Task-level pass | Rate | Attempt-level pass | McNemar vs fixed |
|---|---:|---:|---:|---:|
| `fixed` | 8/20 | 40.0% | 8/20 (40.0%) | — |
| `fixed_retry` | 12/20 | 60.0% | 71/150 (47.3%) | +4 retry-only, `p=0.125` |
| `evolving_retained` | 8/20 | 40.0% | 8/20 (40.0%) | 0 discordant, `p=1.0` |
| `evolving_reset` | 8/20 | 40.0% | 8/20 (40.0%) | retained vs reset: `p=1.0` |

`fixed_retry` 的 task-level 提升全部来自 retry-only tasks，说明在固定分布中多采样确实能提高 any-attempt；它没有改变 policy、harness、proposal 或继承状态，因此不能单独证明自我改进机制变强。

### 修改与回滚

| Arm | Round | Candidate | Validation | Decision |
|---|---|---:|---:|---|
| retained | 1 | `edge_empty` | 5→5/10 | rollback |
| retained | 2 | `simple_loop` | 5→5/10 | rollback |
| retained | 3 | `example_trace` | 5→4/10 | rollback；regressed `HumanEval/45` |
| reset | 1–3 | `edge_empty` repeatedly | 5→5/10 each | rollback |

所有 arm 最终仍为 harness v0，fingerprint `b6a16c128dd1`。retained history 改变了 proposal 顺序与选择（`edge_empty` → `simple_loop` → `example_trace`），但在本配置下没有产生可测的 held-out 迁移。该负结果不能外推为“记忆无效”；更准确的结论是：**仅保留 rejected-candidate records，而缺少 evidence-scoped retrieval，未能在当前候选库和 validation 分辨率下转化为改进能力。**

### 成本

| Arm | Calls | Input tokens | Output tokens | Wall seconds |
|---|---:|---:|---:|---:|
| `fixed` | 20 | 4,020 | 3,037 | 361.2 |
| `fixed_retry` | 150 | 29,925 | 22,910 | 2,669.7 |
| `evolving_retained` | 150 | 27,343 | 21,775 | 3,183.6 |
| `evolving_reset` | 150 | 27,313 | 21,856 | 2,662.9 |

分类成本见 `results/analysis/costs.csv`。proposal/selection 的模型调用和 token 都为 0；evolving arms 的差异主要来自 development 与 validation probe 的采样延迟。

### 两个失败案例

- `HumanEval/119`：括号平衡任务中返回两个字符串的直接拼接，而不是 `"Yes"`/`"No"`；四个 arm 全部失败。
- `HumanEval/59`：最大质因数任务中返回最小质因数；`fixed_retry` 的 8 个样本有 1 个正确解，evolving/fixed 均失败。

完整响应、抽取代码、stderr 与各 arm 对照见 `results/analysis/failure_traces.md`。

## 复现

### 1. 单元测试

```powershell
python -m pytest tests -q
```

### 2. 主实验

输出目录必须是新的；不要覆盖已有的 `results/raw/main_run_v1`。

```powershell
python -m harness_lab.runner `
  --out results/raw/main_run_v2 `
  --rounds 3 `
  --max-new-tokens 192 `
  --batch-size 4
```

### 3. 结果分析

```powershell
python -m harness_lab.analyze_results `
  --run results/raw/main_run_v1 `
  --data data/HumanEval.jsonl `
  --out results/analysis
```

### 4. PPT

```powershell
python presentation/build_deck.py `
  --run results/raw/main_run_v1 `
  --analysis results/analysis `
  --out presentation/rsi_preparation.pptx
```

## Artifact map

- `results/split_manifest.json`：30/10/20 fixed split 与 family。
- `results/raw/main_run_v1/cases.jsonl`：470 个完成的 case-level 记录，包含响应、抽取代码、评测、tokens 与 latency。
- `results/raw/main_run_v1/rounds.json`：每轮 failure analysis、proposal、validation delta、accept/rollback 与继承状态。
- `results/raw/main_run_v1/harnesses.json`：harness 版本与完整 prompts。
- `results/raw/main_run_v1/memory_active_snapshots.json`：retained/reset 主动记忆快照。
- `results/analysis/overall.csv`、`summary.json`：四臂总体结果和 Wilson 区间。
- `results/analysis/paired_final.csv`：同一 held-out task 上的配对结果与 McNemar。
- `results/analysis/per_family.csv`：family-level 结果。
- `results/analysis/per_round.csv`：每轮开发与 validation 结果。
- `results/analysis/costs.csv`：development/proposal/probe/selection/final 分类成本。
- `results/analysis/failure_traces.md`：具体失败轨迹。
- `presentation/rsi_preparation.pptx`: 10-slide presentation; `presentation/build_deck.py` rebuilds it.
- `reports/paper_answers.md`：三篇论文结构化对照与三个讨论题。
- `reports/discussion.md`：10 分钟讲稿提纲、失败案例、下一步与讨论问题。
- `reports/experiment_results.md`：完整实验报告与限制。

## 解释边界

- 单模型、单采样配置、20 个 held-out task；Wilson 区间与 McNemar 仅作描述，不构成跨任务/跨 prompt 的因果不确定性。
- proposer 是确定性控制器，不是 LLM harness designer；因此不能把结果外推为“LLM 不能发现好 harness”。
- HumanEval family 标签由实验者定义，不是官方字段。
- 评测使用临时 Python 文件隔离，但不是操作系统级安全沙箱。
- 本实验不证明 RSI 已实现，也不证明 retained memory 普遍无效；它只说明当前 rejected-candidate history 在这一配置下没有产生可测的 held-out 改进。
