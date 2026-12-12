# 人工否定、视觉解释与最终产品语义边界审计（2026-11-21）

## 审计结论

所述当前行为准确：明确否定会设置 `relation=tension`、`review_required=true`，但段级 `semantic`
仍保留视觉解释。按照本管线已经确认的“段级视觉优先，早先人工用于核验、发现和标识矛盾”契约，
**这不是实现错误，也不需要把seg33产品自动改为断层泛称。**

当前记录已有三层不同字段：

| 层级 | seg33当前值 | 含义 |
|---|---|---|
| `graphic_semantic` | 推覆体边界 | 38\|2实线＋三角面产生的视觉证据解释 |
| `semantic` | 推覆体边界 | 当前段级标定决定 |
| `product_semantic` | 推覆体边界 | 转换阶段从同一DecisionRecord派生的当前产品语义 |
| `relation/review_required` | tension / true | 人工明确否定仍在复核，不是静默接受 |
| `conflict_refs` | explicit_feature_negation等 | 否定证据已独立登记 |

因此“视觉证据”和“产品输出”在数据模型中并非同一字段；只是按现行权威规则，它们在本例取得相同语义。
`product_semantic`不是另一个重新标定器，转换仍只读冻结DecisionRecord。

## 为什么不能从否定自动推出产品泛称

“不是推覆体边界”只排除一种解释，并未正向证明它是正断层、逆断层或一般断层。
如果把否定直接转换为 `product_semantic=断层泛称`，实际上是在没有正向证据时创建新的产品决定，
同时违反段级视觉优先原则。

同样，review本身也不等于产品裁定点：它表示证据仍有张力，不能暗中承担“覆盖产品语义”的第二权威通道。

## 若未来要求产品服从逐段人工裁定

需要新增一个**独立、显式的产品级裁定**，至少包含：

```text
feature_id
product_semantic（正向产品值，或明确的withheld/pending状态）
product_override_authority=final_feature_product_adjudication
ruling_date / evidence / ruling_id
```

推荐保持：

```text
graphic_semantic = 推覆体边界       # 视觉证据不删除
semantic = 推覆体边界               # 段级标定证据决定保留
product_override_semantic = 断层泛称 # 仅来自新的产品级裁定
product_semantic = 断层泛称          # 转换只读该显式override
relation = tension                  # 反证继续保留
```

此时还必须单独声明该产品override是否影响codebook拟合；不能因转换产品被覆盖就静默修改段级证据分布。
在当前视觉标定模型下，默认应继续用 `semantic` 拟合codebook，产品override只影响该要素输出。

## 当前处置

- 不为seg33创建产品override；
- 不改变其当前GML/Lite语义或07码MLE样本；
- 新增回归锁定：明确否定只创建复核状态，不自动派生正向产品泛称；
- 本轮为边界审计，未修改生产代码、DecisionRecord、GML/Lite或epoch。

如果后续用户明确下达“seg33最终产品不得为推覆体边界，应输出某具体类型/泛称/未决”的产品级裁定，
再按上述独立通道实施，不能复用早先否定文字隐式推断。
