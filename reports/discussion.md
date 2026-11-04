# 讨论材料：问题、失败案例与下一步

## 建议的 10 分钟结构（对应 10 页 PPT）

1. 问题：当前任务变好不等于未来更会改进（0.5 分钟）
2. 三篇论文的对象、反馈、更新与继承状态（1.5 分钟）
3. 为什么正确、困难的新任务仍可能没有学习价值（1 分钟）
4. 用什么证据区分 current-task gain、retry 与 improvement ability（1 分钟）
5. Harness² demo 的执行、反馈与 accepted-state 路径（1 分钟）
6. 四臂实验设计与固定划分（1 分钟）
7. Held-out 结果：retry 与 history 分开看（1.5 分钟）
8. 两次具体失败轨迹（1 分钟）
9. 候选修改、validation、rollback 与成本（1 分钟）
10. 下一步和开放问题（0.5 分钟）

## 核心结果

- `fixed`：8/20（40.0%），20 次最终策略调用。
- `fixed_retry`：12/20（60.0%），150 次最终策略调用；attempt-level 为 71/150（47.3%）。
- `evolving_retained`：8/20（40.0%），90 次 development + 40 次 validation probe + 20 次 final 调用。
- `evolving_reset`：8/20（40.0%），同样的 90 + 40 + 20 调用结构。
- 两个 evolving arm 的 proposal 与 selection 都是确定性控制器，模型调用数均为 0。
- `fixed_retry` 相对 `fixed` 的 held-out 差异为 4 个 task，全部是 retry-only，配对 McNemar `p=0.125`；这是采样收益，不是 harness/policy 改进。
- retained 与 reset 的 held-out 结果完全一致，`p=1.0`。retained history 改变了后续 proposal 的顺序与选择，但在当前配置下没有观察到 held-out 迁移收益。这个结果不能证明“记忆无效”，只能说明这份 rejected-candidate history 与当前 proposal/validation 机制没有产生可测的改进价值。

## 两个具体失败案例

### 1. `HumanEval/119`：返回值类型错误，所有 arm 共同失败

任务要求判断两个括号串能否重排拼接成平衡串，返回 `"Yes"` / `"No"`。模型实现为：

```python
# Check if concatenating in any order results in a balanced string
return (lst[0] + lst[1])
```

它返回了拼接后的字符串，而不是判定结果；首个测试 `match_parens(['()(', ')']) == 'Yes'` 直接断言失败。`fixed`、`fixed_retry`（8 次尝试）、`evolving_retained` 和 `evolving_reset` 均失败。这说明“增加采样”与“保留拒绝历史”都不自动解决一个稳定的规格理解错误。

### 2. `HumanEval/59`：retry 找到正确解，但不是 harness 学会改进

任务要求返回最大质因数。fixed/evolving 返回最小质因数：

```python
for i in range(2, int(n**0.5) + 1):
    if n % i == 0:
        return i
```

`fixed_retry` 的 8 个样本中有 1 个正确实现，使用反复除以因子的迭代分解并记录最后一个因子，因此该 task 在 any-attempt 口径下通过。该差异说明 retry 可以从固定分布中采样到更好答案，但没有改变 policy、harness、proposal 或下一轮可继承状态，不能单独作为 RSI 证据。

## 候选修改为何没有带来 held-out 收益

| Arm | Round | Candidate | Validation | Decision |
|---|---|---:|---:|---|
| retained | 1 | `edge_empty` | 5→5/10 | rollback |
| retained | 2 | `simple_loop` | 5→5/10 | rollback |
| retained | 3 | `example_trace` | 5→4/10 | rollback；regressed `HumanEval/45` |
| reset | 1–3 | `edge_empty` repeatedly | 5→5/10 each | rollback |

所有 accepted harness 仍为 v0，fingerprint `b6a16c128dd1`。retained 的 rejected history 让 proposal 从重复 `edge_empty` 变成了 `simple_loop`、`example_trace`，但没有候选通过严格 validation 提升门槛。可能的解释包括：候选库过小、10-task validation 分辨率不足、failure signature 过粗、以及 rejected record 没有包含足够的 evidence 来支持“针对当前失败机制的编辑选择”。

## 一个可测试的下一步

**Evidence-scoped failure cards under equal budget**

把记忆从“候选 ID 拒绝列表”改成短 failure card：

```text
failure signature → evidence snippet → attempted edit → validation delta → scope/family
```

在相同 proposal / probe / final 预算下比较五种条件：

1. retained evidence-scoped cards；
2. 只保留最近一轮；
3. 保留但跨族 shuffle；
4. stale cards（延迟两轮才可见）；
5. no-op cards（只保存但不检索）。

指标：

- held-out 同族/跨族首轮 pass；
- 达到同样 validation 提升所需候选数；
- 重复错误候选率；
- 新失败出现后第一次 proposal 的命中率；
- 旧任务回归率；
- proposal、probe、selection 与 final execution 的分类成本。

关键不是再保存更多文本，而是检验 **memory 是否被正确检索、匹配并用于当前失败**。

## 希望讨论的问题

1. 如何把“更会改进”操作化为跨任务族指标，而不只是一轮 validation 分数？
2. 记忆粒度应是完整轨迹、压缩 failure card，还是“失败签名 → 证据 → 编辑 → 验证结果”的四元组？
3. 严格 validation 提升容易受 10 个样本的波动影响；是否应使用配对 bootstrap、回归惩罚或重复 validation seed？
4. 在 0.5B 本地模型上得到的负结果，哪些部分可能随模型规模和工具空间变化？
5. proposal tokens、validation probes、final attempts 与 wall time 应如何折算成公平预算？
6. 是否需要冻结一个跨轮次重复测量集，专门测“面对新失败时第一次 proposal 的质量”？

## 材料边界

本实验只覆盖 harness 循环；SynCo 的数据循环与 Self-HPO 的 policy 参数更新仅做阅读和比较。它不训练模型，不证明 RSI 已经实现，也不声称 retained memory 在其他任务、候选库或验证预算下同样无效。
