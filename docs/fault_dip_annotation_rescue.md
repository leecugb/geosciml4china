# 断层倾角与普通产状注记的类别闭合

## 原则

普通地层／片理产状注记与断层倾角注记属于不同的语义体系。空间邻近不构成跨类赋值、竞争或反证依据。

断层倾角配对只接受：

- 原生断层类注记；
- 当前辅助点语义体系内的注记；
- 图幅profile明确登记的断层倾角注记类别。

普通 `产状注释` 的历史空间回退和局部恢复通道已废止。即使普通类数字与断层b点最近、双向唯一，也不能因此进入断层倾角产品。

## 人工注记归属

`data/fault_dip_annotation_adjudications_<key>.json` 保存明确的人工归属，至少绑定：

- 原生注记层、CHFCAC和 `_src_id`；
- 原生数字正文与规范化倾角；
- 普通产状层、CHFCAC和 `_src_id`；
- 普通产状原生 `GZBBAD`；
- 裁定者、日期和原话；
- `disposition=general_attitude`、`fault_b_assignment=false`。

装载时重新核验原生键、源ID、正文及倾角，任何不一致均fail closed。合成点空CHFCAC不得与原生键冲突。

人工普通产状归属只确认真实宿主，不作为断层倾角的反向票，也不改变其他合法断层注记。

## 类别审计

`_fault_dip_annotation_class_audit_<key>.csv` 对每个可解析数字保存：

- 原生注记ID、类别和正文；
- 是否允许进入断层倾角池；
- `eligible_fault_annotation`、`excluded_non_fault_annotation_class` 或 `adjudicated_general_attitude`；
- 人工普通产状宿主；
- `spatial_cross_class_competition_used=false`。

该表与人工归属JSON进入epoch。原生注记、属性和几何均不修改。

## K45C002004结果

专家A裁定：

- CHFCAC=001612注释隶属CHFCAC=000413产状点，75°；
- CHFCAC=001528注释隶属CHFCAC=000294产状点，50°；
- CHFCAC=001556注释隶属CHFCAC=000342产状点，70°；
- CHFCAC=001557注释隶属CHFCAC=000341产状点，60°。

3组归属复核全部关闭。此前由普通类空间恢复产生的8个断层倾角全部撤销，最终保留4个断层类配对，110个断层产状点中4个已知、106个unknown。

DecisionRecord数组、codebook逐要素产品、251条movementSense和全部几何不变。仅7个断层产品的文字描述同步删除8个被撤销的倾角。

最终验收见 `artifacts/K45C002004_dip_annotation_class_separation_20261206/class_separation_acceptance.json`。本修复收紧语义边界，不宣称覆盖率或独立地质准确率提升。
