# Harness 自改进小实验：结果、审计记录与解释边界

## 1. 研究问题

本实验区分三种看似相近、实际不同的现象：

1. **当前任务收益**：固定 policy 下，harness 改动是否提高 held-out 任务通过率；
2. **采样收益**：在固定 harness 下增加 retry，是否提高 task-level any-attempt 通过率；
3. **改进能力**：跨轮保留哪些状态后，后续轮次能否提出、选择和保留更好的 harness 修改，并在未见任务族上迁移。

实验只覆盖 harness 循环。policy 权重、HumanEval evaluator、held-out test、候选 edit library 与接受规则全部冻结。

## 2. 数据与 schema

- 数据集：OpenAI HumanEval，`data/HumanEval.jsonl`
- SHA-256：`32177fed1818b2371df52e3fe41ba8e0695e6428c667dab1afb4e2328e0daf60`
- 字段：`task_id`, `prompt`, `canonical_solution`, `test`, `entry_point`
- 评测：将候选函数与正式 `check(candidate)` 放入隔离临时文件执行；记录 pass/fail、failure signature、stderr、timeout、runtime。
- 划分：10 个实验者定义语义族 × 6 题；每族固定 3/1/2。
- 30 evolution / 10 validation / 20 held-out test。
- 精确 IDs：`results/split_manifest.json`。

在 development 阶段，每轮先执行 30 个 evolution tasks，按 failure signature 提出一个候选 edit，再在 10 个 validation tasks 上 probe。只有 validation pass 严格提高才 accept，否则 rollback。held-out test 只用于最终比较。

## 3. 四臂设计

| Arm | Harness 变化 | 主动记忆 | 调用预算 |
|---|---|---|---:|
| `fixed` | v0 | 无 | 0 dev + 0 probe + 20 final |
| `fixed_retry` | v0 | 无 | 0 dev + 0 probe + 150 final |
| `evolving_retained` | 3 轮 propose→probe→accept/rollback | accepted/rejected 都保留 | 90 dev + 40 probe + 20 final |
| `evolving_reset` | 同上 | 每轮清空 rejected history，仅继承 accepted harness | 90 dev + 40 probe + 20 final |

所有 proposal/selection 都是 10 项预声明 edit 上的确定性控制器，模型调用数为 0。这样可以把“harness 历史是否有用”与“LLM proposer 本身是否更强”分开。

## 4. Held-out 结果

| Arm | Passed | Rate | Attempt-level | Calls |
|---|---:|---:|---:|---:|
| `fixed` | 8/20 | 40.0% | 8/20 (40.0%) | 20 |
| `fixed_retry` | 12/20 | 60.0% | 71/150 (47.3%) | 150 |
| `evolving_retained` | 8/20 | 40.0% | 8/20 (40.0%) | 150 |
| `evolving_reset` | 8/20 | 40.0% | 8/20 (40.0%) | 150 |

配对结果：

- `fixed_retry` vs `fixed`：4 个 retry-only tasks，0 个 fixed-only，McNemar `p=0.125`。
- `evolving_retained` vs `fixed`：0 个 discordant tasks，`p=1.0`。
- `evolving_retained` vs `evolving_reset`：0 个 discordant tasks，`p=1.0`。

因此，在本配置下：

1. retry 提高了 any-attempt 通过率，但没有改变可继承的 policy/harness/proposer；
2. retained history 改变了后续 proposal 选择，但没有产生可测的 held-out 迁移；
3. 不能从 20 个 held-out tasks 推断 retained memory 普遍无效。

## 5. 每轮候选与回滚

| Arm | Round | Candidate | Parent→Candidate validation | Decision |
|---|---|---:|---:|---|
| retained | 1 | `edge_empty` | 5→5/10 | rollback |
| retained | 2 | `simple_loop` | 5→5/10 | rollback |
| retained | 3 | `example_trace` | 5→4/10 | rollback；regressed `HumanEval/45` |
| reset | 1 | `edge_empty` | 5→5/10 | rollback |
| reset | 2 | `edge_empty` | 5→5/10 | rollback |
| reset | 3 | `edge_empty` | 5→5/10 | rollback |

最终所有 arms 的 harness version 仍为 0，fingerprint `b6a16c128dd1`。

Retained arm 的主动记忆从 1 条增至 3 条，proposal 顺序由 `edge_empty` 变为 `simple_loop`、`example_trace`；但在 10-task validation 上没有任何候选 strict improve，因此没有接受态变化。可能的限制是：候选库只有 10 项、failure signature 过粗、10 个 validation task 分辨率不足、rejected record 不含足够 evidence 以支持跨族匹配。

## 6. 成本

| Arm | Calls | Input tokens | Output tokens | Wall seconds |
|---|---:|---:|---:|---:|
| `fixed` | 20 | 4,020 | 3,037 | 361.2 |
| `fixed_retry` | 150 | 29,925 | 22,910 | 2,669.7 |
| `evolving_retained` | 150 | 27,343 | 21,775 | 3,183.6 |
| `evolving_reset` | 150 | 27,313 | 21,856 | 2,662.9 |

每个 evolving arm 的 150 次调用为：90 development execution、40 validation probe、20 final execution。proposal 与 selection 的模型调用、tokens、policy latency 均为 0。固定 arm 的 wall time 较低不仅因为 calls 少，也受到 CPU 推理与 batch 差异影响；不能把 wall time 直接视作单一预算单位。

## 7. 两个具体失败轨迹

### 7.1 `HumanEval/119`：规格理解错误，所有 arm 共同失败

任务要求返回 `"Yes"`/`"No"`，模型返回两个输入字符串的直接拼接：

```python
def match_parens(lst):
    # Check if concatenating in any order results in a balanced string
    return (lst[0] + lst[1])
```

首个测试 `match_parens(['()(', ')']) == 'Yes'` 立即失败。`fixed`、`fixed_retry`（8 次）、`evolving_retained` 与 `evolving_reset` 都是 wrong answer。这个案例说明：稳定的规格理解错误不会因为更多相同分布采样或保留一条 rejected edit 而自动消失。

### 7.2 `HumanEval/59`：retry 找到正确解，但没有 harness 学习

任务要求最大质因数；fixed/evolving 返回最小质因数：

```python
for i in range(2, int(n**0.5) + 1):
    if n % i == 0:
        return i
```

`fixed_retry` 的 8 个样本中 1 个使用反复除法与最后因子记录，因而 task-level 通过。这个增益来自 sampling，不是 proposal 或 accepted-state 的改进。它正好对应“pass@k/any-attempt 不能单独作为 RSI 证据”的论点。

## 8. 解释

- **统计**：20 个 held-out tasks 很小；Wilson 区间与 McNemar 只作描述，不构成跨任务分布的强因果推断。
- **机制**：确定性 proposer 不是 LLM 自动设计器；负结果不能外推到更强的 harness designer。
- **任务**：HumanEval family 标签由实验者定义；语料以短函数为主，不能代表 open-world 任务。
- **安全**：临时 Python 文件提供行为隔离，不是 OS 级沙箱。
- **结论边界**：本实验没有证明 RSI，也没有证明记忆无效。它提供的是一个可审计的 harness 循环和一组负结果：在当前候选库、验证集与记忆表示下，retained rejected history 改变了搜索路径，但没有带来可测的 held-out transfer。

## 9. 下一步

测试 memory 是否**被检索和使用**，而不只是被保留：

```text
failure signature → evidence snippet → attempted edit
→ validation delta → scope/family
```

在匹配 proposal/probe/final 总预算下比较：retained evidence cards、recent-only、shuffled、stale、no-op。主要指标是跨族首轮 pass、proposal hit rate、重复错误率、回归率与 validation cost。

## 10. Artifact map

- 原始 cases：`results/raw/main_run_v1/cases.jsonl`（470 条）
- 轮次：`results/raw/main_run_v1/rounds.json`
- harness：`results/raw/main_run_v1/harnesses.json`
- 记忆快照：`results/raw/main_run_v1/memory_active_snapshots.json`
- 总体：`results/analysis/summary.json`, `overall.csv`
- 配对：`results/analysis/paired_final.csv`
- family：`results/analysis/per_family.csv`
- 轮次与成本：`results/analysis/per_round.csv`, `costs.csv`
- 失败轨迹：`results/analysis/failure_traces.md`
- 论文答案：`reports/paper_answers.md`
- 讨论提纲：`reports/discussion.md`
