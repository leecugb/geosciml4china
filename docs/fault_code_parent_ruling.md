# 走滑码级父类与段级旋向

## 规则

图幅注册表可以显式声明某个GZEEB码只表示走滑父类，不携带方向：

```json
{
  "semantic": "走滑断层",
  "direction_semantics": "none_at_code_level",
  "segment_refinement_policy": "preserve_directional_evidence",
  "mle_direction_inheritance_allowed": false
}
```

这三个语义约束必须同时成立：

1. 码级只确定 `走滑断层`，不产生左行或右行；
2. 合法段级左型／右型走滑断层是父类的相容细化，保持段级产品和证据来源；
3. 没有段级方向证据时，只输出走滑泛称，`movementSense`保持unknown。

仅写 `semantic=走滑断层` 不足以启用新行为，避免改变旧图幅的码级继承和缺口复核。

## MLE隔离

仅由码级父类裁定得到泛称的记录使用：

- `source=human_ruling`；
- `relation=code_level_parent_ruling`。

它们可以形成确定的产品父类，但不进入段级MLE分子或分母。否则码级人工父类会再次成为段级统计样本，形成循环论证。逐要素人工左右行裁定和算法段级直接证据仍按既有资格入样。

码级MLE proposal可以保留作诊断，但有效 `codes.GZEEB[code].semantic` 必须保持走滑父类，不能再由多数方向覆盖。

## 缺方向不是矛盾

显式声明码级不带方向时，段级unknown direction是合法终态，不生成“走滑族缺旋向判别依据”pending。没有该显式声明的其他图幅继续执行原缺口复核。

## 原生码键归一

GZEEB MLE按 `_norm_code(native_code)` 归组。`11`、`11 `和`11.0`不得形成平行码级群体；注册表、统计样本和codebook必须使用同一规范化键，原生字段文本本身不修改。

## K45C002004实证

专家A于2026-12-06裁定：GZEEB=11在本图幅只标识走滑断层，不带方向含义。

最终产品：

- 30条左行保持段级证据结果；
- 14条右行保持不变；
- 7条无方向段落走滑泛称并排除出MLE；
- 251条断层的 `movementSense` 和几何全部不变；
- 非11码DecisionRecord哈希全部不变；
- 12个断层倾角配对不变；
- A23开放矛盾为0。

最终验收见 `artifacts/K45C002004_gzeeb11_strike_slip_20261206/code_parent_acceptance.json`。这是一项图幅级码义裁定，不是全局码表规则或独立地质准确率评价。
