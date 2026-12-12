# 显著沉积间断与单实线整合的级联顺序

## 问题

单实线两侧均为地层时，通用规则容易直接返回“整合接触”。但如果两侧存在严格、显著的时代间断，该通用语境不得提前截获对象。

`calibrate/gzbd.py::solid_side_contact_rule()` 现在先检查 `_significant_age_gap_units()`：间断成立时进入既有间断通则，而不是直接落整合。

## 间断不等于自动角度不整合

间断通则只排除整合，不自动制造具体角度或平行类型。若存在受守卫的独立角度／平行线形，
`enforce_contact_evidence()`只在该线形许可范围内完成亚型细化，其他线形不得覆盖间断族级。
没有独立专属线形时：

- `semantic=""`；
- `status=unresolved`；
- `review_required=true`；
- `relation=unresolved_unconformity_subtype`；
- `self_support_semantic` 保留原始不整合族级建议。

码级codebook中的整合先验不得覆盖这一严格间断结果。

## C042实证

CHFCAC=000409／feature_id=408：

- 左侧葡萄沟组N2p，时代秩1202；
- 右侧奇尔古斯套组C2q，时代秩602；
- 区间完全分离，严格时代差600；
- `_significant_age_gap_units=True`；
- 原系统结果为resolved整合接触。

修复后进入“不整合接触（先验建议→04/24）”，但没有独立角度／平行线形，因此最终仍为unknown。专家“角度不整合”可以另走human_ruling细化，但不能由年龄秩直接自动赋角度。

同一修复共使17条对象从resolved整合回退为unknown，未混入其他语义类型。最终双根重放和原生哈希验收通过，见 `artifacts/K45C001004_unconformity_priority_final_20261206/gap_repair_acceptance.json`。

这是开发可见图幅的通用规则修复，不是独立盲测准确率或覆盖率提升。
