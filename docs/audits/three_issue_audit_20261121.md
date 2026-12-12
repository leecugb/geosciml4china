# 三项断层视觉整合问题审计与修复（2026-11-21）

## 结论摘要

| 问题 | 审计结论 | 处置 |
|---|---|---|
| 复活断层专属核验不可达 | **成立；活动断层专属分支也被同一通用分支遮住** | 用显式互斥分支路由修复，并做真实JWD证据验证 |
| 明确否定被广义相容吞掉 | seg33在当前产品中已有tension，但**架构缺口成立**：过去依赖未规范化裁定文字形成distinct | 新增独立 `feature_negated_semantics` 与 `explicit_feature_negation` 通道 |
| 弱证据未完整固化 | “文字降信不降票”已在前轮修复；**冻结证据结构不足仍成立** | 扩展DecisionRecord，冻结票仓、继承前语义、aux强弱与弱成员引用 |

## 1. 复活/活动断层专属分支

原级联中“非正/逆/推覆/走滑/复合”的通用老盖新发现分支会先接住复活断层和活动断层，
后续 `elif structural_type == 复活断层/活动断层` 因而不可达。

新增 `structural_self_support_branch()`，将推覆核验、复活核验、活动核验、通用推覆发现和不分支五类显式互斥。
真实JWD结果：

- 复活断层26段；
- 修复前aux专属注记0、第四系切割/控制注记0；
- 修复后15个带aux段具有正/逆产状专属注记；
- 修复后26段全部具有切割或控制第四系证据；
- seg63、74的继承前段级语义恢复为复活断层，不再先被通用分支写成推覆体边界。

活动断层在本幅当前终态无实体段，专属路由由纯函数回归覆盖，不能伪称有本幅实段验证。

## 2. 明确否定与类别相容分账

`断层泛称`与`推覆体边界`可以在类别轴上相容，但这不能推出“人工允许推覆解释”。
`decision_with_graphic()` 新增 `feature_negated_semantics`：当段级结果属于人工明确否定集合时，
无论类别关系是否compatible，都返回 `relation=tension`、`review_required=true`，同时保留视觉段级结果。

DecisionStore既支持结构化 `negated_semantics`，也能从既有seg33裁定“不属于推覆体边界”提取否定对象。
seg33当前冻结结果：

```text
semantic=推覆体边界
relation=tension
review_required=true
conflict_refs=[prior_human_or_self_support, explicit_feature_negation]
```

即旧裁定没有删除，视觉差异也不再依赖“断层泛称（07否定后兜底）”这串未规范化文字偶然形成冲突。

## 3. 弱证据和段级细化完整冻结

GZEEB DecisionRecord新增并纳入逐记录哈希：

- `own_segment_semantic`：码级继承前的段级语义；
- `evidence_votes`：结构化逐项票仓；
- `aux_verdict / aux_vote_weight / aux_strength / aux_group_count`；
- `weak_aux_evidence`：弱组合原因及ambiguous/unsupported成员；
- `name_semantic / name_semantic_relation`；
- 对应三联体和辅助点 `evidence_refs`。

转换侧只读DecisionStore复用同一DecisionRecord类，因此没有第二条字段丢失路径。

本幅310段全部保存继承前段级语义，293段具有非空结构化票仓。129个带aux verdict的段中：
107段为强证据2票，22段为弱证据1票；其余181段无aux票。弱组合和弱成员引用可从冻结库直接回溯，
不再需要重新运行标定才能知道“为何只有1票”。

## 回归与生产验证

- 对象级测试覆盖复活/活动路由、广义相容下的明确否定、弱证据字段哈希防篡改、
  从标定CSV＋三联体＋辅助点状态自动组装冻结证据；
- 全量回归 **300 passed / 2 skipped**；
- 与上一优化纪元相比，最终semantic/source/review **零变化**，本轮没有借补证据暗中翻案；
- A25仍为169/169，旧160＋accepted 9；
- 转换期没有重标定；
- 业务核验 **32 PASS / 0 WARN / 0 FAIL**；
- `canonical_semantics_accepted=true`；
- 最新隔离根：`jwd_g4c_three_issue_audit_20261121`；
- DecisionRecord库：`ad395131a4fd5efe777322ffb47ac7a82960b0f6d4419e072472a32984d231ec`；
- epoch：`f402fc49b60bf85af6eb5508eddebdec3b9fb32e1b126095871ef25ae71a680b`。

未覆盖原始MapGIS、旧正典产品或正式GeoPDF；跨图幅盲评和正式PDF重签不在本轮范围内。
