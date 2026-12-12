# 原生图面第一视觉语义

MapGIS原生线形、子图几何和合法产状组合是地质语义的第一信息来源。mapgis2shp负责忠实解码和渲染这些图形；geosciml4china负责将它们组织成可审计的DecisionRecord、codebook和GeoSciML产品。

## 干净图幅引导与原生几何规范化

`onboard(root, key, ...)` 在图幅已有 `SLIB`、但没有任何统一或旧版图形语义注册表时，生成
`data/graphic_semantics_<key>.json`，显式设置 `visual_semantics=True`，并保存五个可用库文件的
SHA-256。只有 SLIB 文件而没有该开关时，视觉结构仍可能只是“可渲染、未评估”，不能把它误记为
已参与地质语义判别。已有统一或旧版配置及其 `visual_semantics` 值保持不变，缺 SLIB 时不生成配置。

填充三角面的识别只规范化外轮廓：重复顶点、连续重复点和位于凸包边上的共线点可被视为存储冗余，
凸包必须恰为三个顶点且具有非零面积。该简化仅用于视觉形态判别，不修改原生几何、库载荷或渲染坐标；
四边形、退化面和非有限坐标不得因此变成三角齿。


| 原生视觉证据 | 第一地质语义 |
|---|---|
| 纯虚线 | 推测断层 |
| 纯虚线＋唯一左／右行钩证据 | 推测左／右型走滑断层 |
| 单实线＋正断层产状点 | 正断层 |
| 单实线＋逆断层产状点 | 逆断层 |
| 实线＋三角齿／三角面 | 推覆体边界 |
| 合法走滑钩线 | 走滑断层及段级左／右行 |

这些产品的来源为 `visual_semantics`。只要视觉证据满足自身的形态、宿主、方向和组合门槛，就不能被名称、码级签名、覆盖先验或codebook反向覆盖。

## 产状 Subgraph 视觉语义

| 原生几何形态 | 视觉状态与语义 |
|---|---|
| `strike_dip`：单走向线＋垂直短刺 | resolved → 地层产状 |
| `double_strike_dip`：双平行走向线＋短刺 | resolved → 片理产状（用户于2026-12-10裁定1249，指纹绑定） |
| `wavy_strike_dip`：波浪形走向线＋附着短直倾向线 | resolved → 片麻理产状 |
| `strike_triangle`：走向线＋附着三角形 | resolved → 面理产状 |
| `overturned_strike_hook`：走向线＋回转钩＋箭头 | resolved → 倒转层理 |
| `fold_hinge_arc_arrow`：长主轴＋内部相交开放弧线＋端部三角 | resolved → 褶皱枢纽产状（用户于2026-12-12裁定1273，指纹绑定） |

褶皱枢纽是线状测量，不是平面片理。其东向初始轴与 MapGIS 逆时针角满足
`trend=(90-native_ccw_angle)%360`；GML 使用 `gsmle:Lineation` 的 `trend/plunge`，
而不是 Foliation 的 `azimuth/dip`。平面走向⊥倾向质量门、宿主片理/片麻理先验和平面码级拟合
不得覆盖该图形直判；未核实 CGI `lineationType` 专用词时保持 unknown，不虚构受控词。

产状视觉证据沿 `_attitude_calibration.csv` 的 `graphic_visual_family/graphic_visual_status/
graphic_visual_semantic/graphic_eligibility` 进入 DecisionRecord 的 `visual_family`，再进入 codebook
`decision_products.visual_family/graphic_semantic`。`AttitudeRec` 和 `site_observation_view` 同时保存
最终 `sem_type` 与 `visual_family/visual_status/visual_semantic/graphic_ref/graphic_fingerprint/
graphic_eligibility`，GML 描述保留原生形态、状态和指纹。最终地质类型与原生视觉形态是可分别审计的字段，
原生码义、宿主规则和 R4' 等张力不得因视觉字段接入而被删除。

## 优先级与分账

1. 先解码原生线形、子图和产状组合，形成第一视觉语义；
2. 再使用属性、名称、覆盖、码级MLE和其他直接证据进行验证或补充；
3. 缺失或冲突的段才执行codebook继承；
4. 继承只改变转换产品，不把段级DecisionRecord升级为直接视觉已决，也不重新进入MLE。

`code_signature` 只作为码级验证信号，不能取代纯虚线的独立视觉证据。具有 `visual_form` 守卫且 resolved 的纯虚线可以进入 `visual_semantics` MLE来源；没有决定性视觉证据的码级签名仍被排除。

当图幅 `fault_semantics_<key>.json` 的 `gzbd_semantics` 对某一原生码声明
`code_level_inheritance_allowed=false` 时，只禁止该码的 `codebook_fallback`，不改变已挣得的
`segment_evidence`。MLE 分布继续作为审计信息，未决和 review 段不再被该码回填；段级语义、
源结构冲突和原生编码仍完整保留。直接第四系等已决记录不受此开关影响。

## 冲突处理

原生视觉语义优先不等于消除冲突。名称、人工裁定、码级先验或其他证据与第一视觉语义相异时，保留 `tension`、审查状态和原始反证，不通过多数投票或名称覆盖静默改写视觉结论。

“分歧未裁定”或“先验建议”记录若已有 resolved 原生视觉语义，且与有效码级语义不一致，必须写入
`_gzbd_conflicts_<key>.csv`，问题类型明确为 **MapGIS源数据结构矛盾**，状态为 `pending_review`。
`mapgis_source_quality_<key>.json` 同步保存 `conflict_type=mapgis_native_structure_conflict`、
`source_origin=mapgis_native_data_structure` 和原生证据引用。自动登记只表示 candidate/pending，
不自动升级为 confirmed 编图错误；后续 codebook 冲突继承可以继续，但不关闭该冲突，也不视为已解决。

推覆体边界仍需实线＋三角齿，活动断层仍需活动性专属样式，正逆断层产状仍需合法组合，走滑钩仍需真实几何和宿主方向门槛。
