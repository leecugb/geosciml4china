# 断层编码—语义标定专项审计（2026-11-24）

## 范围与结论边界

审计原生线形、断层产状组合、自支持票仓、段级 DecisionRecord 与 native-code MLE。严格 PASS 只表示结构/装配一致，不等于所有断层性质已确定；unknown、codebook 多义和源图形问题必须分账保留。统一批根为 `_generalization_a_class_fault_semantic_20261124`，机器可读总账见同目录 `fault_semantic_calibration_audit.json`。

## 已确认并修复的算法问题

### 1. 双短线变体旋转约定未进入方向计算

45 个旧近平行项中，35 个全部为 1519。注册表已经给出 1519=E-CCW，但旧实现只给箭头变体应用约定，导致这些点被默认按 N-CCW 误算为近平行。几何自动挣得 tick 变体也没有返回其获胜约定。

已同时修复注册用户册与自动挣得通道。重跑结果：

- J45C003003：4 个 1519 全部恢复垂直，A29 近平行 WARN 消除；新增两组合法组合，seg81 恢复逆断层、seg92 恢复正断层；
- K44C001003：31 个 1519 全部恢复高角度/垂直并变为 unique_support，GZEEB 段级语义不变；
- 这 35 项是算法误报，不是源 MapGIS 编图错误。

同类问题还出现在箭头变体：J43C002003 的 1851 原生基准形指向南，但未显式写 `rotation_convention` 的注册项被一律按 N-CCW 处理，覆盖了 glyph 注册表中的 180° 基准，造成大量反侧误判。现已明确“显式约定 > glyph rotations conv/base > 主 b profile offset > N-CCW 缺省”的优先序。其余 11 幅无 1851 点，不受影响；J43C002003 单独按修复后约定重跑，旧 77 组/8 组均不得直接作为最终数量引用。修复后 b47 方向偏差为 2.825°，b 点方向状态为 unique_support×128、ambiguous×3，最终形成 88 组（逆59、正29），方向闸拒绝0，严格 31/0/0。

### 2. 晚期组合方向闸与区间倾角

J44 两组长距离组合已作为 verify-only accepted 样本回归，空间追索等晚期组合现在与主路共用最终方向闸。断层倾角范围已全链路支持，`40～35` 保留原文并输出 lower=35、upper=40，不再拒判或取中值。

### 3. 码级证据原子与 MLE 自我强化边界

新增 `code_signature_hit / cover_evidence_kind / cover_edge_distance_m` 并冻结到 DecisionRecord：

- `code_signature` 是同码聚合后由同码段继承的推测签名，保留段级产品效力，但排除独立 MLE，另记 `excluded_code_signature`；
- `near_edge` 仅作 1 票弱佐证，不能独立形成“推测断层”；零长度 Point/MultiPoint 接触不是沿覆盖边缘，`point_contact` 不投票。共享边界、近边缘非接触和 Q 内强证据继续有效。J45C004002 seg2 位于 C1TK 内，仅端点接触第四系边界，已降为 unresolved/断层泛称；点接触修正及弱佐证降级后，其他独立语义均未改变。
- J45C004002 原生 01 的“推测41”经逐行复核属于 near_edge，不是码级签名。最初仅凭票文本作出的签名判断已纠正，当前实现以显式证据原子为准，不依赖事后文字猜测。自支持优化后，原生 01 有效样本为 68 段：逆32、左行31、右行3、推覆2，unknown74；最高票为逆断层 47.1%，码级不再输出具体标签。

### 4. 多义码不得写成强证

新增 `mle_top_share / mle_mixed`。唯一最高票不足半数时保留分布和段级产品，但 confidence 明示“多义、最高票不足半数”，不再出现 `强证(109段·38%)` 的自我夸大。并列仍保持 `MLE未决`。

完整回归：**377 passed / 2 skipped**。求交返回 `None` 的几何实现差异也按无有效接触处理，不冒充点接触或有效覆盖证据；独立样本不足 10 段的码级分布只能标薄证，不再出现 `强证(1段·100%)`。

## 已自动解决的归属候选

### J45C004003 aux133：结构引导改属 F001

旧基线中 aux133 距 F115 约 202m、夹角 3.7°，距 F001 约 203m、夹角 89.4°。当前结构引导重归属已自动完成 F115→F001，恢复 89.415°、unique_support；无需人工改属，也不应将原生角度判为编图错误。

## 仍需人工处理

### A. J45C004003 九点：已定为其他地质含义，不再存疑

用户确认 #49、#50、#51、#82、#83、#84、#85、#86、#89 确实与断层近似平行，不能解释为断层上盘运动方向双短线，代表其他地质含义。现以逐点 `role=other_geologic` 退出全部断层辅助点语义池；不得扩展为整码 1281 排除，具体其他类型保持待定，不称 confirmed 编图错误，原生 WT 与角度不改。

重跑核验：1281 点由 234 降为 225，九点不再进入任何三联体；近平行项 0，A29 PASS，严格 31/0/0；aux133 仍正确归属 F001，114 个逆断层组合不变。质量账为 `adjudicated_non_attitude=9、resolved=9、review=0、candidate=0、confirmed=0`，不再列存疑。图件已改用 # 原生行号和非断层产状角色措辞：`J45C004003_nine_1281_other_geologic.png`。

### B. J45C004002 原生 01：自支持优化与码级多义定版

用户确认 seg2 位于 C1TK 内，端点接触第四系边界不构成推测依据。现以 `cover_boundary_metrics` 显式区分共享边界与 Point/MultiPoint，`point_contact` 不再获得 near_edge 票；near_edge 进一步降为 1 票弱佐证，不能独立形成“推测断层”。直接 Q 内、覆盖、产状、走滑钩、老盖新和其他拓扑证据保持原有权重。

最终原生 01 的 142 段为：unknown 74 段不参与 MLE；其余 68 段为逆32、左行31、右行3、推覆2，最高票为逆断层 47.1%，没有仅凭 near_edge 形成的推测段。码级 `semantic=""`、`source=MLE多义`，保留完整分布，不再输出具体单一标签；段级语义不变。严格结果 31/0/0，完整核验账为 `J45C004002_self_support_optimization_verification.json`。

### C. 不需裁定的未决

K44C002004 原生 16 为推测×1、推覆×1，继续 MLE 未决；其他证据不足段继续 unknown，未知段不进入 MLE，不要求为消除 unknown 而人工强判。

## 当前代码 12 幅统一结果

采用主批前两幅、四个独立小组、J43C002003 箭头约定修复根、J45C004003 九点角色裁定根、J45C004002 自支持优化根及其余图幅串行优化根的同一当前代码产品，所有严格第二轮 DecisionStore 均保持不变：

- 合计 **370 PASS / 3 WARN / 0 FAIL**；WARN 均为 A07（I44C001001、J45C003003、M45C004002）的 Contact 未决，J45C004003 的九点裁定后 A29 已转为 PASS；
- 原生 GZEEB 2361 段 = **1089 个独立 MLE 样本 + 1204 个 unresolved + 68 个 code_signature**；逐码 `native_total=segs+excluded_unresolved+excluded_code_signature` 全部闭合；
- 所有出站组合方向闸完整，未决方向闸项 0；1519 近平行误报 0；不变量问题 0；
- 码级 3 个 mixed plurality（J43C002003 原生 01 推覆 43.8%、J45C004002 原生 01 逆 47.1%、J45C004003 原生 01 逆 42.9%），均 `semantic=""`、`source=MLE多义`；K44C002004 原生 16 为推覆 1 段但仅标薄证，不再把 1 段写成强证；
- 机器可读总账：`_generalization_a_class_fault_semantic_20261124/fault_semantic_calibration_audit.json`；逐图幅汇总：同目录 `.md`。
