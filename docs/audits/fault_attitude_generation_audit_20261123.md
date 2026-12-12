# 断层产状生成专项审计（2026-11-23）

## 范围

审计子图身份、倾角注释配对、a/b/a-b/a-b-a 组合、运动性质和 GeoSciML 产状块。数量 PASS 只证明装配一致，不等于所有组合语义合理。

## 168 三角形角色误判与修复

J45C004003 的 168 为空心三角形闭合标记，显然不是 1281 双短线或倾向箭头。旧角色歧义门仅比较高宽，忽略已解析的 `closed_marker` 几何身份，导致 114 个组合全部“角色歧义”，119 个产状块全部 `no_movement_sense`。

修复：明确非 a 几何（闭合标记、箭头、钩、单线等）不得参与 a 角色竞争；double_tick、complex、未知或解码失败仍保留保守歧义。另修复编图噪声变量 `_cls` 覆盖字形字典的变量遮蔽。

真实重跑结果：

- 168 不再触发角色歧义；
- 114 个组合均按自身几何判为逆断层产状点；
- A22=(107,0,7,0,4,1)，119/119 全部入六类标签；
- movementSense=`reverse×114、no_movement_sense×5`；
- A09/A22/A24/A26 均 PASS，A29 仅保留双短线近平行 WARN；
- 完整测试：342 passed / 2 skipped。

175 的 `complex` 字形仍保留通用歧义，不因 168 的修复而自动放行。

## 175 鱼骨状箭头暂定编图错误

用户核实 J43C002003 的 175 不是单箭头，而是类似鱼骨箭头，本幅暂定为编图错误。该裁定只对本幅生效，不把 `complex` 全局改成非产状类，也不把 175 重新解释为合法 a/b 变体。

落地机制：

- 图幅级 `fault_aux_code_semantics_J43C002003.json` 注册 `175: role=exclude`，按符号码整码退出归属、配对与运动学组合，而不是只登记 aux140/149/150/151/152/153 六个序号；
- 原生 WT、SLIB 和六个点的编码、坐标、角度均不修改；`_fault_aux_excluded_J43C002003.csv` 逐点保留排除原因、暂定状态和原生值未改标记；
- `mapgis_source_quality_J43C002003.json` 新增 `FAULT_AUX` 分账，只有显式 `confirmed_cartographic_error` 才计确认源缺陷，普通排除不冒充编图错误；
- 码级裁定册和排除清单均进入内容哈希 epoch，防止产品只绑定转换结果而未绑定裁定来源；
- 其他图幅或未裁定的 `complex` 字形继续保留角色歧义。

本轮完整回归：**344 passed / 2 skipped**。首轮未显式加入原生解析模块路径导致的 `pymapgis` 导入失败已用项目指定 `D:\mapgis2shp\src` 纠正后重跑；未通过修改测试期望或跳过反证制造通过。

隔离重跑使用 `_generalization_a_class_j43_175_final/J43C002003`，不覆盖旧正典产品。真实重跑结果：

- 175 六点全部进入排除清单，辅助点关联表 368→362，新表 `sub_no_raw=175` 为 0；`FAULT_AUX confirmed=6`，全部带 `provisional=True`；
- 原两个 `chain_extracted` 存疑组合恢复按自身侧别判别：F069 a256–b238=正断层产状点，F164 a300–b318=逆断层产状点；两者原有归属歧义降信注记仍保留；
- 原先被角色歧义关闭的 70 个 `spatial_nearest` 候选全部恢复，另有 3 个结构引导重归属和 2 个扩档空间追索，总计 77 组：逆 50、正 27，`a-b=23`、`a-b-a=54`，角色歧义=0；
- 两个 `spatial_nearest_ext` 为 F013（6966m）和 F005（6283m），均使用既有用户授权的 4–8km 扩档规则并保留独立来源标记；本次未修改距离阈值，也不把结构 PASS 解释为这两组已经人工逐组地质验收；
- A22 六类标签由旧基线 `(0,0,0,0,108,6)`、合计 114/116，变为 `(37,17,13,9,39,1)`、合计 116/116；
- movementSense 由 `no_movement_sense×116、sinistral×3` 变为 `no_movement_sense×40、normal×26、reverse×50、sinistral×3`；DisplacementValue 仍为 119/119；
- 严格第二轮 31 PASS / 0 WARN / 0 FAIL，DecisionStore 核验前后哈希不变；原生 11 个合同图层与 LINESTY.lib/Subgraph.lib 均和源文件 SHA-256 一致；
- 完整核验账：`_generalization_a_class_semantic_final_report/fault_attitude_adjudication/J43C002003_subgraph175_ruling_verification.json`。

比较边界：旧根目录是此前版本基线，当前根还包含此前已经实现的探针优化等改动。因此，上述辅助点、角色歧义和组合恢复可直接核对 175 裁定效果；Contact/A25 等跨版本数量差异不得全部归因于 175。下述 J44 裁定又补齐了晚生成组合的最终方向闸，因此本节 77 组统计是该闸修复前的隔离快照，不冒充最新代码的统一版本验收。

## J44 两组长距离组合人工核验接受

用户根据全幅定位与局部原生图面确认：J44C004002 F017/seg13 的 a1034/a1035–b1033（a-b-a，链弧总跨度 8344m，补位臂 4830m）与 a1042–b1041（a-b，空间距离 4101m）两组长距离组合均正确。

落地采用既有 `fault_triplet_adjudication_examples_J44C004002.json` + A30 独立回归，而不是 `fault_aux_point_overrides` 强制成组：

- 两份 accepted 样本仅由 verify 读取，auxchain 源码不得读取该文件；生产线仍须独立生成相同成员、实体和 form；
- 两组记录保留原生 GZEEB=05、成员、距离、来源和可视化证据；不得据此自动接受其他长距离组合；
- A30 不预设 movement verdict，共用方向末端闸仍须通过；样本文件进入 epoch；
- 审计发现空间追索在旧方向闸之后生成，导致晚期组合 `direction_check` 空白。已提取幂等共用闸并在全部组合最终出站前重跑；反侧 b/近平行 a 不得借晚期通道绕过；
- 新增 3 项方向闸契约测试，完整回归为 **347 passed / 2 skipped**。

真实重跑结果（`_generalization_a_class_j44_long_ruling_final/J44C004002`）：

- 两组仍分别由 `chain_extracted` 与 `spatial_nearest_ext` 独立生成，未出现 `adjudicated_pair` 注入；成员、form 和逆断层产状点判别均保持；
- 修复前以新样本回查旧表，A30 明确报 `F017/b1041: direction_check=`；修复后两组均为 `direction_check=通过`，全幅 5 个组合也全部通过同一末端闸；
- **A30=accepted 2 组、不符 0**；严格第二轮 **32 PASS / 0 WARN / 0 FAIL**，DecisionStore 核验前后不变；
- 原生 11 个合同图层与两份 SLIB 均和源文件 SHA-256 一致，accepted 样本已进入 epoch；
- 完整核验账：`_generalization_a_class_semantic_final_report/fault_attitude_adjudication/J44C004002_long_combination_ruling_verification.json`。

## 断层倾角范围（J45C003003 注记 982）

用户裁定：原生 `40～35` 表示该断层的倾角范围而非固定值；断层倾角数值可以是范围。原生定位与互近证据显示 982 与 b605 相距 642.8m，互为最近候选，982 距下一 b 约 25.37km，b605 距下一数值注记约 2.36km。

本次不是为 982 注册 ID 例外，而是补齐通用断层区间倾角链路：

- `semantics/dip.py` 同时接受单值与范围，支持全角波浪号、连字符和小数；`40～35` 规范化为下限 35、上限 40，原始文字、类型和规范标签分别保存；非法或超出 `[0,90]` 的文本仍留异常；
- 配对表与 assoc 增加 `dip_hi/dip_raw/dip_kind`，1:1 最优指派全过程保留范围；GZECE 值匹配按到区间的距离，不取 37.5° 中值；
- `FaultAuxPlane` 携带区间上下限，GML 发射 `GSML_QuantityRange(lower=35, upper=40)`，Lite 与语义渲染显示 `35–40`，不再因浮点转换失败退化为仅倾向；
- 普通地层产状既有区间处理保持独立，未借本裁定改写其反序区间质量规则；
- 新增 17 项范围契约测试（含争议配对、附属说明和 GML 叠加上下限保留），完整回归为 **364 passed / 2 skipped**。

真实重跑结果（`_generalization_a_class_j45_dip_range_verified/J45C003003`）：

- 982 自动与 b605 配对，管线距离 644.9m；本幅仅这一条 range 配对。b605/assoc 与 pairs 均为 `dip=35、dip_hi=40、dip_raw=40～35、dip_kind=range`；旧 `倾角文本不可解析` 异常消失；
- GML 目标平面 `azimuth=167°`，`swe:value=35.0 40.0`，lower/upper=35/40；Lite `observedValue=35–40`，语义渲染加载 `dip_label=35–40`，未退化为仅倾向；
- 测量点 MappedFeature 说明同为 `∠35–40°`；SDS 描述保留 `原生40～35`；GML 叠加读取为 `dip=35、dip_hi=40`，不存在附属输出只保留下限的断层；
- 严格第二轮 **29 PASS / 2 WARN / 0 FAIL**，DecisionStore 核验前后不变，原生合同图层与 SLIB SHA-256 一致；
- 两个 WARN 为既有 5 个显式未决 Contact（A07）和 4 个双短线近平行复核项（A29），继续保留，不能将本图幅称为全语义无警告验收；
- 完整核验账：`_generalization_a_class_semantic_final_report/fault_attitude_adjudication/J45C003003_annotation982_range_verification.json`。

## 九点角色裁定已完成

J45C004003 的 #49/#50/#51/#82/#83/#84/#85/#86/#89 已由用户确定为其他地质含义，不能作为断层上盘运动方向双短线。现已按逐点 `other_geologic` 退出断层辅助点语义池，不再列存疑或 confirmed 编图错误；A29 近平行为 0，严格 31/0/0。详见 `fault_semantic_calibration_audit_20261124.md`。
