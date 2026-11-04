# 三篇论文的结构化对照

三篇工作都把“改进”拆成对象、反馈、更新和继承状态，但优化的循环层级不同：Harness² 主要改外部执行组织，SynCo 改数据生成与学习策略，Self-HPO 同时改 harness 与 policy。

## 1. 总表

| 论文 | 被改变的对象 | 反馈信号 | 更新机制 | 下一轮继承的状态 |
|---|---|---|---|---|
| Harness²: Recursive Agent Harnessing for an Open World | 当前任务的 execution harness；以及跨任务复用的 improvement harness / experience library | 无 ground-truth 时的 contrastive Propose–Probe–Compose 证据、候选执行差异、任务级验证 | 任务内编辑 harness；任务后反思编辑与选中过程，把经验写入库 | 已接受 harness、经验库条目、对后续 propose/probe/compose 的指导 |
| SynCo: Data Synthesis Co-Training for Self-Evolving LLMs via Multi-Agent RL | Synthesizer policy 与 Reasoner policy；生成任务分布 | correctness、任务质量、答案可靠性、任务对当前 Reasoner 的 realized teachability | 在线多智能体 GRPO / co-training，任务进入或退出训练池 | 两个策略、生成任务池、能力画像、被拒绝任务反馈 |
| Self-HPO: Self-Evolving Coding Agents via Harness-Policy Optimization | policy 与 harness，二者交替更新 | verifier 结果、失败轨迹、困难任务上的 pass/失败，以及 RL reward | H-step 搜索 harness；P-step 在该 harness 下做 policy RL；失败难例进入下一轮搜索集 | policy、选中的 harness、不断更新的 hard-task search set |

## 2. 各论文要点

### Harness²

- **对象**：task-level harness 与 harvesting-level 的“改进 harness”两层递归。
- **反馈**：open-world 任务未必有标准答案，因此不只依赖 verifier，而比较同一任务下多个 harness 候选的执行证据。
- **更新**：Propose → Probe → Compose 产生当前任务 harness；随后从 accepted/rejected 编辑及执行轨迹提炼可复用经验。
- **继承**：accepted harnesses 与 experience library。它强调的不只是“这次修好”，而是“下次更会改”。
- **报告中最重要的实证**：WorkBuddy-Bench 77.5 vs no-library 74.4；JobBench 36.0 vs 34.2；leave-one-out reuse 进一步到 79.4 与 37.7。说明经验库本身有可迁移价值，但仍需注意 benchmark 与任务分布。

### SynCo

- **对象**：生成任务的 Synthesizer 与解题的 Reasoner 两套 policy。
- **反馈**：正确答案只是必要条件；任务还要足够好，并对当前 Reasoner 产生可学习的梯度。
- **更新**：双 agent 在线协同训练；根据 realized teachability 对任务进行门控。
- **继承**：两套 policy、任务池、能力画像和 rejected-task feedback。
- **关键数字**：只有 16.2% 生成任务真正产生梯度；事前“可学习性”预测与结果几乎无关（r=0.009），事后 realized teachability 与梯度关系很强（r=0.934）；门控后 gradient-bearing 比例达到 62.3%。

### Self-HPO

- **对象**：policy 与 harness 联合优化。
- **反馈**：candidate harness 在当前 policy 上的 verifier outcomes 与失败轨迹；policy 端使用 RL reward。
- **更新**：H-step 用当前 policy 分析失败并提 harness；P-step 在选中 harness 下更新 policy；训练中的困难任务形成下一轮 search set。
- **继承**：更新后的 policy、harness 与 hard-task set。
- **关键数字**：平均 resolve 57.8% → 64.8%；pass@8 80.0 → 84.8。SWE-Verified 顶层对照为 base **61.0**、harness-only continued search / Self-Harness **65.2**、policy-only RLVR **67.5**、Self-HPO / joint **69.5**。
- **交叉评估**：共享首个 H-step 的 H1/P1 为 **64.3**；policy 更新后的 P1 为 **67.8**；H2 为 **68.6**；P2 / joint 为 **69.5**。此外，H2 + base policy 为 **64.5**、seed harness + P2 为 **64.4**；这两个数来自特定交叉组合，不能标成一般性的 harness-only 或 policy-only 基线。

## 3. 三个讨论题

### (a) 为什么“正确、新颖、困难”的生成任务仍可能没有学习价值？

因为这些是任务的静态属性，不等于 **当前 policy 上的可学习性**。一个任务如果：

- 当前模型总是成功，则没有错误信号；
- 当前模型总是失败，且所有 rollout 同分，则组内优势为零；
- 失败原因超出当前 action space，或反馈无法归因到模型动作；
- 与当前能力分布距离过远，无法形成一小步可实现的改进；
- 评测只给二元结果，无法区分“接近成功”和“完全不会”；

那么它即使形式上正确、原创且难，也不会产生有用的更新。SynCo 的 16.2% gradient-bearing rate 与弱的事前预测直接说明：**难度不是训练价值的充分统计量**。学习价值要求任务位于当前模型的能力边界附近，并能在同一 update group 中产生有区分度的 outcome 或可归因反馈。

### (b) 什么证据能把“修好当前任务”与“更会改未来任务”分开？

至少需要：

1. **固定模型和 evaluator**，只允许 harness 变化，观察 held-out 任务族上的迁移；
2. **跨轮次的反事实证据**：同一新任务上，比较旧 harness + 历史经验 vs 新 harness + 历史经验；
3. **保留/重置 history 的对照**：相同预算下，history 条件应改善下一轮 proposal、validation selection 或首轮通过率，而不只是当前轮 accepted task 的分数；
4. **过程指标**：达到同等验证提升所需的候选数、probe 成本、错误候选重复率、跨族回归率；
5. **旧任务回测与 held-out 前测**：既不能忘记旧能力，也不能只在被优化过的题上提高。

如果收益只在当前题或同模板题出现，随任务数增加而消失，或 history 只让 proposer 更快重复同一局部补丁，这更像过拟合，而不是“改进能力的改进”。

### (c) 如何用 ablation 区分 harness-only、policy-only、joint？为何重试算力不是 RSI 证据？

- **harness-only**：冻结 policy 与 evaluator，只搜索提示、恢复、上下文和工具编排；
- **policy-only**：冻结 harness，只更新模型参数；
- **joint**：交替更新，并做 **old/new harness × old/new policy** 的四格交叉评估。若 joint 只等于两项独立收益，不能声称协同；若 joint 超过二者，且能在新的改进轮次中提出更好的候选，才更接近递归改进。
- **记忆 ablation**：retained vs reset vs shuffled/stale/no-op memory，保持 proposal/probe/final 总预算一致。
- **search-set ablation**：固定初始题集 vs 随 policy 失败模式更新，区分“多搜一点”与“搜索目标本身变好”。

更多 retry 只是从固定分布多采样：它能抬高 pass@k/any-pass，却不改变 policy、harness、proposer、evaluator 或下一轮可继承状态。若把 any-pass 提升当成 RSI，就会把**推理时搜索**误认成**改进机制的改进**。RSI 至少要求后续提出/选择/保留改变的能力提高，并在匹配预算、held-out 任务上复现。

## 4. 与本实验的对应

本实验只覆盖 harness 循环：

- 固定 policy：local-policy；
- 固定 evaluator 与候选编辑库；
- 改 prompt / recovery / context；
- 以 validation 严格提升为接受规则；
- retained vs reset 检验改进历史的增量价值；
- `fixed_retry` 用匹配总调用预算检验“更多尝试”解释。

数据循环与 policy 参数更新留作后续工作，不在本实验中冒充已验证结论。
