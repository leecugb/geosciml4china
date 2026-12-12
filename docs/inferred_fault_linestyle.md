# 推测断层的线形硬门槛

## 规则

推测断层必须有纯虚线或图幅明确声明的虚线变体支持。第四系内部覆盖、码级签名、码级频率和codebook映射只能作为佐证，不能替代线形。

`点-短线相间线` 属于脉动接触表达，不属于推测断层线形；单实线也不能仅凭 `q_interior` 直接形成resolved推测断层。

该门槛同时应用于：

1. 段级直接DecisionRecord；
2. codebook缺失或冲突证据的产品继承。

无合格线形时，直接记录保持未决并标记 `inferred_linetype_required`，产品使用断层泛称，不形成推测断层码级样本。

## 审计字段

- DecisionRecord保存 `relation=inferred_linetype_required` 和同名 `conflict_refs`；
- codebook产品保存 `linestyle_gate_rejected` 与 `linestyle_gate_reason`；
- 原生覆盖类型、原生线形和候选语义继续保留，不能被门槛删除或改写。

## K44C001003 案例

GZEEB=01原由一段单实线 `q_interior` 记录形成推测码本，并向同码46段继承。该路径不符合“推测断层必须有线形支持”的新增用户裁定，应改为未决／泛称。

GZEEB=02的纯虚线直接产品继续保留。GZEEB=39的点—短线相间线属于脉动接触表达，不得作为推测断层线形。修复只收紧证据门槛，不修改原生数据、其他断层类型或098走滑证据。

重放后的产品为：

- 直接推测断层仅4段，全部为纯虚线；
- GZEEB=01的47段全部使用断层泛称，码级合格样本数为0；
- GZEEB=39使用断层泛称，码级合格样本数为0；
- GZEEB产品分账为25段直接、14段码本继承、51段泛称；
- GZBD和GZBBGA的DecisionRecord哈希零变化；
- 验证为PASS 31 / WARN 1 / FAIL 0，双根重放通过，原生哈希不变。
