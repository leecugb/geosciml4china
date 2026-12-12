# 断层具体类型MLE与两级产品兜底

## 优先级

段级断层类型先消费属性性质语义、合法产状／性质点、决定性线形及其他直接证据。没有段级具体类型证据时，转换产品按以下顺序兜底：

1. 唯一且可接受的native-code codebook语义；
2. 码级语义不存在、未决、多义或并列时，断层泛称。

码级兜底只改变codebook逐要素转换投影，不把原DecisionRecord升级为已决，也不表示该段被独立证实在具体类型上。

段级专属线形硬闸只约束本段直接resolved及其MLE入样资格，不否决后续码级产品继承。未决单实线段可继承唯一codebook的推覆等语义；`nappe_linetype_required`等原生反证继续保留，产品标记为`code_fallback`，不得重新进入MLE。

## MLE边界

`_eligible_mle_records()` 对GZEEB排除：

- 空语义、unresolved、review、开放冲突及缺证据引用记录；
- 不符合来源允许集的记录；
- 所有`断层泛称`记录，即使其semantic非空。

码级兜底结果保存在codebook产品中，不回到DecisionRecord，因而不会再次进入MLE。泛称和码级兜底都不进入具体类型MLE的分子或分母。

## 可接受的码级兜底

`_gzeeb_code_fallback_from_entry()`只接受：

- 明确的人工码级父类裁定；
- `source=MLE精化`、唯一最高标签、非多义、非并列且`segs>0`的码级语义。

`MLE未决`、`MLE多义`、并列、空语义和泛称码义不得提供具体类型兜底。

## Codebook投影

码级GZEEB条目保存：

- `fallback_semantic`与`fallback_kind=code_level/generic_fault`；
- `code_fallback_semantic/code_fallback_segments`；
- `generic_fallback_segments`；
- `excluded_generic_fault`；
- `fallback_mle_eligible=false`；
- `not_for_unresolved_decision_record_backfill=true`。

逐要素`decision_products.GZEEB`保存：

- `semantic`：实际转换产品语义；
- `specific_semantic`：段级具体类型语义，任一兜底时为空；
- `code_fallback`与`code_fallback_semantic`；
- `generic_fallback`；
- `fallback_source=codebook_native_code/generic_fault`。

`semantic_from_decision()`核验原生码、DecisionRecord哈希及码级兜底资格。缺少应有兜底标记、篡改兜底语义或对未决／并列code使用具体类型兜底均fail closed。

## K45C001004

GZEEB=05由5条已决逆断层拟合，另外6条未决段通过码级兜底输出逆断层，但DecisionRecord仍保持空语义、unresolved，6条仍排除出MLE。GZEEB=01没有任何具体类型已决样本，34条只能使用断层泛称兜底。

该规则区分产品继承与段级地质证据，不宣称码级兜底等于独立地质证实或准确率提升。
