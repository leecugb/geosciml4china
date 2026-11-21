# A25九组新增关系接受裁定与闭合（2026-11-21）

用户明确回复“接受”，正式接纳以下9组关系：C2ak→D2t、C2ak→D3kz3、D1s→S3-4t、
D2t→D1s、EK→K1kz、EK→K2Y、K2Y→K1kz、N1k→EK、P2q→C1w。

## 裁定实现

新增 `data/a25_relation_adjudications_jwdcheck.json`，没有修改 `EXPECT['kurgan'].relations=160`。
裁定册绑定：

- 旧专家画像160个关系ID排序后的SHA-256：`632aacde5b26c3f4c47340e2439137b4658623f98bf6e6fd6f9a7b8470deb31b`；
- 9个accepted关系的精确GML ID；
- 原画像GML SHA-256、支持段数、段级证据和本次用户裁定来源。

A25核验现在逐ID检查旧160组是否原样保留、9组accepted是否全部在场、rejected是否违规在场，
以及非法target、非contactType和自指。即使未来总数仍为169，只要旧关系被未裁定关系替换，仍不能PASS。

## 闭合结果

```text
GeologicFeatureRelation: 169/169
旧画像160 + accepted 9
旧集合逐ID一致=True
accepted缺失=[]
rejected在场=[]
非法target=0 / 非contactType=0 / 自指=0
```

- 业务核验：**32 PASS / 0 WARN / 0 FAIL**；
- 全量回归：**295 passed / 2 skipped**；
- `canonical_semantics_accepted=true`；
- epoch：`e88dd40276bd262a80c55bcc0d48826136fe1c8b56136f58192e4fda31fcf5fb`；
- 裁定册作为 `human_rulings:a25_relations` 进入epoch源哈希，SHA-256=
  `01c5c923cda3a4c41bf4b66d3eea9da9cf52bfc3592ba28c94e981682820e145`。

最终隔离根仍为 `jwd_g4c_solid_side_rule_v2_20261121`。本步只增加裁定消费、重跑核验和重签epoch，
没有重算或改写段级DecisionRecord、GML/Lite，没有覆盖原始MapGIS、旧正典产品或正式GeoPDF。

MapGIS源质量账中的candidate、confirmed和合法unknown仍按原记录保留；“0 WARN”不表示删除这些质量证据，
也不等于跨图幅泛化证明。
