# geosciml4china 管线逻辑与抽象模型

## 总模型：证据标定—码本继承—冲突审计

**Codebook是MapGIS→GeoSciML的唯一核心转换纽带。具有明确属性语义、线形、辅助点及其他合格证据的要素参与MLE标定；缺失明确证据的要素在转换时继承codebook定义的编码—地质语义；即使目标要素证据与所继承语义冲突，转换仍继承codebook，同时保留矛盾标识、完整证据链和可审计置信度评价，并可作为MapGIS数据结构矛盾的证据材料。冲突样本不得冒充无冲突MLE样本，但冲突不阻断转换继承。转换严格执行codebook，不重新进行段级地质判读。**

## 一句话模型

**原生证据决定系统是否有权已决，DecisionRecord保存段级认识状态，MLE只归纳证据已决子集，Codebook生成带溯源的逐要素转换投影，段级直接证据闸与码级产品继承分轴，GeoSciML只翻译该投影，verify/render只证明结构、样式和可复算性。**

## 1. 分层链路

```text
MapGIS原生图层与SLIB（只读）
  → L0/L1几何、属性、图形参数和原生引用
  → 原生证据解析（线形、名称、产状、注记、两侧实体、空间关系、时代区间）
  → 规则化专家语义判别与反证核验
  → DecisionRecord（段级语义、状态、来源、证据、冲突、哈希）
  → 证据已决子集MLE（按native code拟合码级条件分布）
  → Codebook（codes + decision_products + fold_products）
  → semantic_from_decision()唯一语义入口
  → GeoSciML GML + Lite
  → verify / render / mirror
```

转换阶段不得重新进行地质判读。原生码、L1显示标签和历史建议不得绕过codebook投影形成第二条转换通道。

## 2. 形式化定义

对要素 \(i\)，原生观察为：

\[
O_i=(G_i,A_i,X_i,T_i,H_i)
\]

其中 \(G\) 为几何与图形参数，\(A\) 为原生属性，\(X\) 为空间上下文，\(T\) 为时代区间，\(H\) 为显式人工裁定。

证据解析与规则核验产生段级决策：

\[
D_i=(s_i,q_i,p_i,R_i,C_i,h_i)
\]

- \(s_i\)：段级具体语义，可为空；
- \(q_i\)：`resolved / review / unresolved`；
- \(p_i\)：来源，如`visual_semantics / self_support / human_ruling / unresolved`；
- \(R_i\)：证据引用；
- \(C_i\)：开放冲突；
- \(h_i\)：由规范化决策载荷计算的哈希。

DecisionRecord回答“这一段由什么证据、以什么状态认识”，不是码级统计表，也不是第二转换纽带。

## 3. MLE只归纳合格已决子集

入样指示函数为：

\[
e_i=1 \iff q_i=resolved \land s_i\ne\emptyset
\land R_i\ne\emptyset \land \neg review_i
\land C_i=\emptyset \land p_i\in P_{allow}
\]

并附加：

- 码级父类裁定不得冒充段级独立样本；
- `code_prior/code_signature/registry`不得入样；
- GZEEB的`断层泛称`即使非空也不得作为具体类型样本；
- 所有兜底只写产品投影，不改DecisionRecord，因而不得重新进入MLE。

按规范化native code \(k\) 拟合：

\[
M_k=\operatorname{MLE}\{s_i\mid native_i=k,e_i=1\}
\]

无有效样本、最高票并列或不足唯一多数时保持未决／多义。`native_total`不是MLE分母，`resolved_coverage`不是准确率，排除原因可重叠，只有`excluded_total`是唯一未入样记录数。

## 4. Codebook是两层产品，而非单一码表

### 4.1 `codes`

保存码级条件标签分布、有效样本数、覆盖率、排除原因、人工样本数、视觉族分布和兜底审计。

### 4.2 `decision_products`

保存逐要素实际转换语义、native code、状态、来源、DecisionRecord哈希和兜底类型。转换只消费这一投影。

GZEEB无段级具体语义时，产品兜底为：

\[
P_i=
\begin{cases}
M_{k_i}, & M_{k_i}\text{唯一且可接受}\\
\text{断层泛称}, & \text{其他情况}
\end{cases}
\]

可接受码级语义仅限唯一、非多义、非并列且有有效样本的`MLE精化`，或明确的人工码级父类裁定。普通registry和早期user标签仍只作validation。

**段级直接证据闸不否决codebook产品继承。**推覆／复活／活动等专属线形是段级直接resolved及相应MLE入样的必要条件；未决段则可按本规则继承唯一码级语义，即使其原生线形不足以直接判定该类型。例如单实线段的`nappe_linetype_required`只阻止本段直接判推覆，不阻止`code_fallback=推覆体边界`。原生线形、未决状态和产品来源均须保留，兜底结果不得回到MLE。

此时必须区分：

- `specific_semantic`：段级直接证据语义，兜底时为空；
- `code_fallback/code_fallback_semantic`：码级产品继承；
- `generic_fallback`：无可用码级语义时的泛称产品；
- `fallback_source`：产品来源。

码级兜底允许产品更具体，但不得把段级证据状态升级为resolved。

### 4.3 统一转换原则与当前实现对齐状态

目标原则对所有转换域一致：段级缺明确证据时，只要codebook已有定义，转换即继承编码—地质语义；段级直接证据门槛不在convert重新执行。即使目标要素证据与所继承语义冲突，也继续继承codebook，同时保留冲突、native反证、认识状态和置信度评价。冲突可作为MapGIS数据结构矛盾材料，不自动构成管线FAIL。

| 域 | 目标转换政策与当前状态 |
|---|---|
| GZBD接触 | 已实现缺证据及证据冲突要素继承已定义codebook接触语义，保留冲突、样本量和DecisionRecord哈希；无码义仍unknown |
| GZEEB断层 | 已实现唯一可接受码级语义继承；无码级语义时断层泛称；原DecisionRecord仍未决 |
| GZBBGA产状 | 严格执行codebook逐要素投影与明确人工权威，段级证据用于prepare标定 |
| GZCE褶皱 | 严格执行codebook `fold_products`，不另走原生码查表或转换时重判 |

## 5. 原生证据的确定性约束

- 只有证据集蕴含结论时才允许段级resolved；评分、时代秩、次数和经验区间只能筛查。
- 时代区间必须严格分离才可产生年轻侧；父子包含、重叠、跨代和未知均fail closed。
- 显著沉积间断先于单实线整合语境，只否决整合；角度／平行亚型仍需专属线形或人工细化。
- 段级直接判别中，断层精确重合优先于普通接触解析；接触类型的直接已决不得由时代秩或码级多数类制造。
- 两侧实体使用顶点安全、局部米制、法向射线首个真实区间；空侧和竞争锚点不得赋终态。
- GZEAB完整名称性质优先；GZECE倾角和GZELD运动学／力学码只作参考。
- 走滑钩必须读取Subgraph真实形态；合法产状组合和注记类别必须闭合。
- 类型、方向、盘侧、确定性、活动性、韧性和线宽级别是不同语义轴，不得互相补造。

## 6. 转换与验证的边界

`semantic_from_decision()`核验native code、DecisionRecord哈希、逐要素语义及码级兜底资格。缺失产品、哈希不符、篡改兜底或对未决／并列code使用具体类型兜底均fail closed。

GeoSciML/Lite只把产品语义映射到受控词表。reverse fault等产品词不自动代表段级独立证实；产品来源和段级状态必须另行可追溯。

PASS、原生哈希不变、双根逐字节一致、渲染通过和完整回归只证明工程与结构契约，不证明独立地质准确率。专家评价还需独立gold协议；单专家设计不能计算评分者间一致性。

## 7. 当前模型最需要守住的审计边界

1. **失败证据不得复活**：总体失配／解码失败的证据原子不能凭保留的`visual_status`或`visual_family`重新成为resolved产品。
2. **证据状态不等于产品具体度**：unresolved段可以经codebook输出具体类型，包括原生线形不足以直接判定的类型，但必须显式标为码级兜底。
3. **产品继承不等于证据升级**：兜底结果不得回到DecisionRecord或MLE。
4. **标准字段不能隐藏来源**：GML/Lite消费者应能识别段级直接、码级继承和泛称兜底。
5. **统一码本继承**：缺失明确证据或证据冲突的要素均按codebook继承；冲突保留审计材料，无码义时才保留unknown／泛称。
6. **薄样本披露**：码级唯一标签可以按当前规则兜底，但样本量与“已决薄样本”状态必须随产品可查。
7. **独立评价另账**：开发图幅修复和回放不构成未见图幅泛化或独立准确率。
