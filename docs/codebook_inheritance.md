# 统一Codebook继承与冲突审计

## 原则

Codebook是MapGIS→GeoSciML唯一转换纽带。明确、可追溯的证据用于prepare阶段的段级解析和MLE标定；转换阶段严格执行冻结codebook。

- 缺失明确证据：继承已定义码级语义；
- 目标证据与码级语义冲突：仍继承，保留冲突、反证和置信度材料；
- 码级语义未定义：GZEEB保留断层泛称，GZBD保留unknown；
- 任何继承不得改写DecisionRecord或重新进入MLE。

段级专属线形门槛约束本段直接resolved与MLE入样，不否决后续码本产品继承。

## 单一逐记录投影

`calibrate/codebook.py::_project_record_product()`同时服务产品生成、码级计数与`semantic_from_decision()`校验，避免三套逻辑漂移。

核心字段：

- `semantic`：实际转换产品；
- `product_basis=segment_evidence/codebook_fallback/generic_fallback/unresolved`；
- `evidence_status`：原段级证据状态；
- `segment_semantic`：原段级语义，含review候选；
- `specific_semantic`：仅段级直接产品保留，继承时为空；
- `codebook_semantic/codebook_sample_n/codebook_top_share/codebook_confidence`；
- `code_fallback/generic_fallback/fallback_source`兼容字段；
- `inheritance_conflict/inheritance_conflict_reason/conflict_refs`；
- `decision_hash`。

`semantic_from_decision()`重新计算期望投影，并逐项比较语义、状态、来源、fallback、冲突、样本量和哈希。伪造`resolved/self_support`、篡改fallback来源或样本量均fail closed。

## 失败图形不得复活

总体`signature_mismatch/form_mismatch/recipe_mismatch/invalid_reference/decode_failed/unavailable`的证据原子不得通过保留的`visual_status`重新变成resolved。失败原子的visual family也不用于验证专属线形自支持回退。

这不妨碍后续合法codebook继承，二者属于不同层。

## 冲突材料

继承冲突可来自：

- 段级／自支持语义与继承语义相异；
- 开放`conflict_refs`或`relation=tension`；
- 与继承语义直接相关的原生门槛反证，如码本推覆对应目标段`nappe_linetype_required`。

冲突只影响审计和置信度，不阻断转换。冲突候选不自动等于已确认MapGIS编图错误。

## 产品输出与排除账

Contact和Fault的GML description与Lite均携带：

- product basis与证据状态；
- 码本样本量；
- 继承冲突及原因；
- DecisionRecord哈希。

码本语义导致Contact作为断层重复或非地质对象排除时，`output/geosciml/codebook_product_exclusions.json`保存feature_id、原生码、码本语义、排除原因、产品依据、冲突和DecisionRecord哈希，不以数量变化代替排除证据。

## A31

`verify`新增A31，按GZBD/GZEEB统计：

- 段级直接产品；
- 码本继承；
- 泛称；
- unknown；
- 冲突继承；
- 显式码本排除。

A31核验码本继承的证据状态、码级语义、样本量和冲突原因。存在继承冲突本身不自动FAIL，元数据不一致才FAIL。

## K45C001004验收

最终隔离双根 `artifacts/K45C001004_unified_codebook_inheritance_release_20261207/`：

- DecisionRecord数组与Store SHA完全不变；
- GZBD/GZEEB MLE分布完全不变；
- GZBD：347段直接产品，209段码本继承，其中114段冲突继承；
- GZEEB：6段直接产品，6段码本逆断层继承，34段断层泛称；
- 六段GZEEB=05仍为5样本薄证继承；
- C042继承codebook整合接触，同时保留“不整合接触≠整合接触”冲突；
- Contact由451降为450，新增排除000454已连同其余105条断层重复排除显式入册；
- GML共有496个产品溯源描述，等于450 Contacts+46 SDS；
- A31通过，PASS 32 / WARN 0 / FAIL 0；
- 双根GML、Lite、排除清单和核心产品一致，原生哈希不变。

这些结果证明统一码本转换与审计契约，不证明209段继承或114段冲突继承具有独立地质准确率。
