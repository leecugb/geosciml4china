# Contact语义裁定与编图错误分账

## 两类裁定不能混写

专家工作簿中的“编图错误”是源质量结论，不是GeoSciML `contactType`。逐要素应用时必须拆成：

- 有效地质语义，可为空；
- 源质量状态；
- 原生码、原生线形和反证引用；
- 可选年轻侧、置信度和gold可用性。

空字段不能由系统建议、原生码或统计多数类补齐。

## 三种终态

### 仅语义裁定

`status=adjudicated_semantic` 且有明确语义时，记录为 `source=human_ruling`、`relation=human_ruling`。仍须通过相关线形和实体证据门槛。显式逐要素语义跳过后续码级MLE继承，避免人工结果被统计标签覆盖。

### 语义与编图错误同时成立

例如“侵入接触（编图遗留错误）”。有效语义为侵入接触，同时 `relation=confirmed_cartographic_error`。地质类型可以已决，源质量错误独立保留，两者不互相抵消。

### 仅确认编图错误

没有给出接触类型时：

- `semantic=""`；
- `status=unresolved`；
- `review_required=false`；
- `source=human_ruling`；
- `relation=confirmed_cartographic_error`。

源质量问题已经裁定，但地质语义仍为unknown。原虚线、点线或码级建议不得成为产品标签，也不得进入MLE。原几何、编码、图形参数和反证全部保留。

## K45C002004裁定

源工作簿SHA-256：`e47b70c70c4b8029ee87c2baa0de9b7e9ccba9dac0c023f65620921d7d66ace1`。

32条结果：

- 3条平行不整合；
- 12条“岩性过渡渐变”规范化为“岩性过渡渐变界线”；
- CHFCAC=000600为侵入接触，同时确认编图遗留错误；
- CHFCAC=001806为角度不整合；
- 其余15条仅确认编图错误，保持unknown。

最终GZBD为1436 resolved／136 review／126 unresolved，显式nil contactType为262，confirmed源缺陷为16条。非目标DecisionRecord、GZEEB=11父类、4条断层倾角及全部movementSense不变。

年轻侧、置信度和gold_usable均未填写，因此不自动形成可评分金标准，不计算独立准确率。最终验收见 `artifacts/K45C002004_contact32_applied_20261206/contact32_acceptance.json`。
