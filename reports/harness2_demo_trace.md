# Harness² 最小演示：执行、反馈与 accepted-state 路径

## 环境与命令

仓库：`external/harness2`
固定提交：`6868817518876de8fd170c6a8354daca273b6191`

为 Windows 做了路径/命令兼容修复后，测试结果为 `8 passed`，随后运行最小 accounting demo。最终摘要位于：

```text
external/harness2/runs/demo_portable_fixed/demo.json
```

摘要：2 个任务、0 failed、28 executions、32 editor calls。第二个任务开始前，library 已有 1 个 aggregate 与 1 个 sequential harness entry。

## 路径一：执行

1. 从 task 与当前 harness 读取 system prompt、guardrails、工具说明和长期记忆；
2. 为当前任务并行或顺序生成 base/domain/invariant 等候选；
3. 聚合候选结果，并用编辑器写入工作目录；
4. 执行生成的程序，得到 answer、stdout/stderr 与 trajectory。

本 demo 中 `ledger-1` 的首次实现只把正数金额计入总额，负数和 credit 被过滤。

## 路径二：反馈

失败不是只记录“wrong answer”，而是保留：

- 任务输入与需要满足的 accounting 约束；
- 实际执行输出；
- 候选 harness 的 diff；
- rollout / produced answer；
- contrastive candidate 与 selection 记录。

因此下一轮 Propose 能针对失败机制提出“排除负值”相关的 harness 修改。

## 路径三：accepted state

被接受的具体修改是：

```diff
-total = sum((amount for amount in amounts if amount > 0), Decimal(0))
+total = sum((amount for amount in amounts), Decimal(0))
```

对应可迁移经验是：**accounting 汇总必须同时包含 credit 与 debit，不能只保留正值。** 该经验写入 library 后，`ledger-2` 在开始前就能读取它，最终输出 `Total: 20.25`。

需要注意：accepted state 不只是一段最终代码，而是下一任务可见的 harness 版本与经验库条目；原始任务代码不会直接成为另一个任务的答案。

## 与自建小实验的映射

| Harness² | `harness_lab` |
|---|---|
| task-level harness edit | 十项冻结候选 edit 之一 |
| Probe / compose feedback | evolution failure signatures + validation probe |
| accepted harness | `HarnessState` 版本与 instruction list |
| experience library | `ImprovementMemory` accepted/rejected records |
| library ablation | `evolving_retained` vs `evolving_reset` |

本实验刻意把 LLM 编辑器替换成小型确定性控制器，使每个候选、成本、验证变化和回滚都可审计。
