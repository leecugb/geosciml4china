# 断层段级语义—编码经验MLE模型（2026-11-21闭合版）

> 最新逻辑审计见 `logic_optimization_audit_20261121.md`：弱aux真实降票后，断层样本更新为
> 280个有效段+30个unknown；仅5个原生01码段改变段级语义。最新纪元仍为32 PASS / 0 WARN / 0 FAIL。
> 本文其余数值保留优化前基线用于差分对照。

## 1. 决策与标定边界

断层域现在与地质界线域采用同一两阶段模型：

```text
原生线形/线宽 + 走滑钩 + 断层产状测量组合 + 名称 + 其他自支持证据
→ 每段独立DecisionRecord
→ 仅semantic非空段参与原生GZEEB码的经验MLE
→ 冻结codebook和DecisionRecord
→ GeoSciML转换只读冻结结果
```

对原生码 \(k\) 和段级语义 \(z\)：

\[
\hat P(z\mid k)=\frac{N(k,z)}{\sum_z N(k,z)},\qquad
N(k,z)=\sum_i \mathbf 1(k_i=k,\ z_i=z,\ z_i\neq\varnothing)
\]

- 分组键是 **native_code**，逐要素effective-code裁定不能把段移到另一个编码样本群；
- `semantic=""` / `status=unresolved` 的段不进入 `N(k,z)`、`segs` 或MLE分母；
- 码级最高票并列时 `semantic=""`、`source=MLE未决`，不按字典顺序强取一类；
- codebook多数类不改写任何段级决定，尤其不回填unknown段；
- unknown断层对象仍保留，产品表达为“断层泛称”，但其空semantic不变；
- 注册表/早先人工保存在 `validation_semantic`，只作核验，不覆盖MLE或明确段级视觉。

### 1.1 a/b与走滑钩是复合证据，不是裸符号直判

产状测量性质来自两级处理：

```text
识别a(1281双短线)与b(1894倾向箭头)的图形身份
→ 自支持宿主归属、距离带、a-b/a-b-a组装、侧别与方向闸
→ 正断层产状点 / 逆断层产状点 / unresolved
```

走滑性质同样来自两级处理：

```text
识别走滑钩图形要素
→ 自支持宿主链、钩头世界方向、所在盘及可选钩对几何解析
→ 左行 / 右行 / unresolved
```

因此，裸1894不直接等于正/逆断层，裸238/239也不直接等于左/右旋。只有组装或解析成功的复合结果才进入段级 `self_support_semantic`；失败或证据不全者不贡献该性质标签。宿主段仍可凭其他独立证据判义，但不能借用失败组合伪造正逆或走滑方向。

本幅118个a与59个b组装成59组a-b-a，产状组合给出54逆、5正；其余34个孤立b不产生正/逆verdict。8个钩构件形成4组完整解析，给出3左行、1右行。辅助点数量与未知断层段数不是同一统计对象。

## 2. 本幅段级结果

| 段级来源 | 段数 | 说明 |
|---|---:|---|
| visual_semantics | 61 | 25推测 + 10推覆 + 26复活 |
| self_support | 220 | aux、钩、名称、GZELD、覆盖、老盖新和活动拓扑等 |
| unresolved | 29 | 性质未知；产品保留断层泛称，但不参与codebook |
| **合计** | **310** | — |

281个有效段的性质分布为：推测断层138、逆断层94、推覆体边界16、复活断层26、
正断层3、左型走滑3、右型走滑1。另有29段性质未知。

线宽级别独立保存：一级261、二级23、三级26；级别不充当运动学性质证据。

## 3. 原生GZEEB码的经验MLE

| 码 | 原生段 | MLE有效段 | 排除unknown | MLE语义 | 有效段占比 | 段级分布 | 旧注册表核验 |
|---|---:|---:|---:|---|---:|---|---|
| 01 | 155 | 131 | 24 | 推测断层 | 70% | 推测92；逆34；正3；推覆2 | 断层 |
| 04 | 25 | 25 | 0 | 推测断层 | 100% | 推测25 | 推测断层 |
| 05 | 49 | 45 | 4 | 逆断层 | 100% | 逆45 | 逆断层 |
| 07 | 10 | 10 | 0 | 推覆体边界 | 100% | 推覆10 | 推覆体边界 |
| 16 | 1 | 1 | 0 | 右型走滑断层 | 100% | 右行1 | 右型走滑断层 |
| 18 | 3 | 3 | 0 | 左型走滑断层 | 100% | 左行3 | 左型走滑断层 |
| 28 | 20 | 19 | 1 | 逆断层 | 58% | 逆11；推测5；推覆3 | 区域性大断裂 |
| 31 | 26 | 26 | 0 | 复活断层 | 100% | 复活26 | 复活断层 |
| 41 | 21 | 21 | 0 | 推测断层 | 76% | 推测16；逆4；推覆1 | 边界断裂 |
| **合计** | **310** | **281** | **29** | — | — | — | — |

这些码级结论不能被读成“同码所有段都等于多数类”。例如01码仍保留34个逆断层段、3个正断层段、
2个推覆段和24个unknown段；28码的二级线宽也不因码级多数类为逆断层而丢失。

## 4. 矛盾、未决和级别质量账

- **29个unresolved**：不是FAIL，不进入codebook；完整ID和哈希见未决CSV。
- **seg33**：三角面视觉判为推覆体边界；旧逐要素否定裁定保留为显式tension，不再覆盖视觉。
- **8个级别张力**：seg99、100、113、117、124、236、267、277；均为图形线宽级别与GZEEE属性级别相异。
- **3个confirmed编图矛盾**：seg96、143、258的逆断层编码/压性与正断层产状点反证继续保留。
  它们在当前段级证据票中不能得到唯一性质时，也合法落入unknown并被排除MLE。
- GZEEB质量账：`resolved=272 / review=9 / unresolved=29 / candidate=9 / confirmed=3`。
  candidate由seg33性质张力与8个级别张力组成，不能与confirmed混用。

Lite SDS视图逐段保存 `visual_level / attribute_level / level_relation`；GML描述同步携带级别注记。
unknown段的 `structural_type=断层泛称` 仅用于保留产品对象，不会被误计为codebook样本。

## 5. 生产与验证

- 最终隔离根：`jwd_g4c_fault_mle_closed_20261121`；
- DecisionRecord库SHA-256：`cac8023fa2688f9f2645844d29368eacf56a13cf0042f145cc45cf145a837cc3`；
- epoch：`676b0d9ad0278ec25aef4d43bb25d4e9709d2f4bf8f583d62a2003ae95d85404`；
- 9个码均满足 `native_total = segs + excluded_unresolved`；有效段合计281、排除合计29；
- codebook链接的DecisionRecord哈希与实际决策库一致；
- 转换期 `codebook_resolver=0`，没有重标定；
- 业务验证 **31 PASS / 1 WARN / 0 FAIL**，唯一WARN仍是A25关系画像差异；
- 全量回归 **288 passed / 2 skipped**；
- `canonical_semantics_accepted=false` 继续保留，没有因模型闭合而冒名全幅专家验收；
- 未覆盖原始MapGIS、旧正典产品或正式GeoPDF。

## 附件

- `fault_mle_codebook_summary_20261121.csv`：9个码的MLE样本、排除数、分布和注册表核验；
- `fault_mle_unresolved_segments_20261121.csv`：29个不参与codebook的段；
- `fault_mle_closed_summary_20261121.json`：段级计数、质量账、Lite分布、决策库和epoch哈希。
