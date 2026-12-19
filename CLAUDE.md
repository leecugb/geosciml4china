# geosciml4china 项目指引

中国区调图幅 MapGIS→GeoSciML 4.1 转换·DZ/T 0179-2025 语义样式·渲染·验证包。

## 单源纪律（2026-09-28 起）

- **本包是唯一正典源**。D:\JWD 下的 `geosciml/` 与 `geosciml_render/` 是冻结历史副本，
  禁止再编辑；JWD 驱动脚本（build_geosciml.py 等）切换前仍消费冻结副本。
- 产出文件（style JSON 等）内嵌元数据串仍含旧包名（`geosciml_render/stylegen.py` 等）——
  为保双幅逐字节一致刻意保留，更名须同步重生成并对账。

## 布局

```
src/geosciml4china/
  sheets.py    图幅注册表（唯一图幅参数源；env G4C_ROOT_<KEY> > *.toml > 包内默认）
  data.py      包数据 accessor（XSD 树/CGI 词表/DZ-T 色库+SVG 花纹/ICS，~4MB 随包分发）
  cli.py       g4c 入口（sheets/data/stylegen/stylegen-fault/build/verify/render）
  convert/     MapGIS·L1 → GeoSciML GML + Lite 六视图（含 build.py/verify.py 驱动）
  render/      语义→样式（stylegen/stylegen_fault）→ 渲染 + L1 镜像核验
tests/         冒烟（28 项；图幅数据缺失机器自动跳过图幅用例）
```

## 关键契约

- `convert.config`：消费方读模块常量（`config.GML_OUT` 等），`init_sheet(key)` 切换图幅；
  常量来自 sheets 注册表，包内零路径硬编码。
- 图幅项目 = 磁盘目录：`geojson/L1/` + `output/geosciml/` + `data/或根下的裁定层/登记册`。
- 管线序：**stylegen(WP引导) → build → stylegen(本轮Lite定版) → verify**；WP前置仅为build单元源，
  最终面元/断层样式不得读取上一轮Lite。render 前 F3 样式动态重生自动兜底。
- 命名空间占位 `geosciml4china.example.org`（NAMESPACE_FINAL=False；A19 闸控替换，单点 config）。
- 产出 GML/lite 必须保持可复算：任何改动后跑 `g4c build --sheet kurgan|yingjisha` +
  `g4c verify` 双幅全绿，并与基线对 sha256。直接 build/verify 默认要求 DecisionStore；
  仅旧项目可用显式 `--allow-legacy-missing-decision-store` 进入兼容路径并打印横幅。
- **DecisionRecord（2026-11-21 起）**：`calibrate/decisions.py` 生成不可变逐要素决策库
  `decisions_<key>.json`，codebook 链接其内容哈希；Contact/A25/GZEEB/GZBBGA/C6 必须优先
  消费同一快照，禁止转换时重新标定。旧项目缺库才允许兼容回退。`calibrate/quality.py`
  另行生成 MapGIS 源结构质量账，candidate/unresolved/confirmed 不得混用。
  FAIL 仅用于结构/装配错误；显式未决与专家画像差异记 WARN，不把源数据缺陷称为管线失败。
- **Codebook 唯一核心纽带（早期定版；2026-12-01 实现纠偏）**：最终 codebook 除 `codes`
  码级映射外，必须由同一 DecisionStore 生成 `decision_products` 逐要素转换投影，保存
  native_code、产品语义、状态和 decision_hash。Contact/A25/GZEEB/GZBBGA/C6 及镜像过滤一律
  经 `semantic_from_decision()` 消费该投影，C6须按稳定要素ID逐条对账而非只比较Counter；
  禁止直接以 `DecisionRecord.product_semantic` 形成平行出站通道；投影码值、语义或哈希与记录不符必须失败。
  DecisionStore 在场而 codebook
  缺席时，在语义入口立即 fail closed；仅整库缺席的旧项目可进入声明的兼容路径。
  GZBD/GZEEB 的早先码级 registry/user 仍仅作 validation，不改写段级决定、不回填 unknown；
  GZBBGA/GZCE 的合法用户编辑按既定权威生效，显式逐要素人工裁定保持优先。GZCE 褶皱在
  codebook 在场时必须消费码级语义或 `fold_products` 逐要素产品，再映射受控 profile URI，
  不得另走原生码查表或直接读取褶皱裁定注册表。
- **走滑movementSense出站一致性（2026-12-19修复）**：转换侧必须复用DecisionStore标定侧
  `strike_slip_sense_evidence()`，点层与098线层同段左右行混合、未知旋向均留空，禁止按CSV行序
  后写覆盖；存在`explicit_feature_negation`时不得发射钩旋向。普通review、人工逆断层或合法
  斜滑本身不删除唯一且合法的独立走滑分量，原生反证继续留账。
- **GRG内部子包与产状证据闭环（2026-12-12实现）**：运行时文法唯一来源为包数据
  `data/geospatial_expressions.json`，历史artifact只作冻结快照；`geosciml4china.grg`
  只执行声明式描述子约束并返回全部候选、逐约束结果、完整grammar_hash和native_refs，
  不调用legacy语义回退、不自动满足evidence_gate。外部SLIB driver可调用该核心，但其
  独立legacy分支不得冒充GRG匹配。生产集成当前仅限GZBBGA产状Subgraph证据信封
  `graphic_grg`，由既有attitude分类形态适配描述子，因此不是该分类器的独立验证；
  信封进入`_attitude_calibration.csv`，不得进入`graphic_candidates`、段级语义、
  Codebook语义、GML或Lite，DecisionRecord数组与decision_hash保持不变。未适配形态
  保持not_applicable，1273等无表达式形态不得补造候选。`G4C_ABLATE=grg`仅关闭GRG
  附件与序列化，不影响原生解码、既有分类、注册闸或产品；缓存键须含消融状态和文法哈希。
  GRG异常只写error信封，不得把有效原生结果改判decode_failed；注册指纹/形态守卫失败时
  信封总状态为`guard_rejected`，原始表达式结果仅保留在`match_status`，不得仍冒充有效matched。
  详见`docs/grg.md`。
- **原生视觉语义→紧凑地质语义（2026-12-08用户定版）**：MapGIS的结构与语义相对松散，
  完整地质语义常需人工视觉把几何、线形、子图、注记、属性和空间关系组装起来，不能只靠
  属性表或数据结构直读。原生图面及mapgis2shp忠实渲染共同构成第一视觉语义来源与核验参照；
  原生属性仍是证据，但不得取代图面视觉。geosciml4china的任务不是机械改变文件格式，而是以
  codebook为唯一核心纽带，把这种视觉依赖、结构松散的数据转换为可审计、机器可读取、查询、
  验证和再渲染的紧凑GeoSciML语义结构。自支持地质语义判别是视觉→地质语义转换引擎，负责
  原生证据解析、专家规则核验、矛盾发现与标识、置信度评价，并评估MapGIS源数据结构的逻辑一致性。
  视觉渲染和自支持判别都不是独立地质真值；源结构缺陷、编图矛盾、解析未决和规则冲突必须分账，
  不得把已决覆盖、视觉相似度或渲染通过称为独立地质准确率。
- **证据标定—码本继承—冲突审计（2026-12-07用户明确的总原则）**：Codebook是MapGIS→GeoSciML
  唯一核心纽带，转换严格执行codebook。具有明确属性语义、线形、辅助点及其他合格证据且无开放冲突的
  要素解析参与MLE标定；缺失明确证据的要素在转换时继承codebook已定义的编码—地质语义；证据冲突要素
  保留矛盾标识、完整证据与S×I×F等置信度评价依据，不得冒充无冲突已决样本。**冲突不阻断codebook继承**：
  只要codebook已定义编码—地质语义，即使目标要素证据与之冲突，转换仍继承该语义，并把冲突作为置信度评价或
  MapGIS数据结构矛盾材料；原生反证不得删除，矛盾不自动构成管线FAIL。段级证据门槛用于prepare标定，
  convert不得重新判读或否决codebook继承。GZEEB与GZBD均已按统一投影实现缺失／冲突证据继承；
  产品显式保存`product_basis/evidence_status/segment_semantic/codebook_semantic/codebook_sample_n/
  inheritance_conflict/decision_hash`，A31分账验收，`codebook_product_exclusions.json`记录码本排除。
  K45C001004统一重放为GZBD 347段直接+209段码本继承（114段冲突继承）、GZEEB 6段直接+6段码本继承+
  34段泛称，DecisionRecord与MLE分布不变；这只是转换覆盖变化，不是独立准确率。
- **GZBD先验的核验与置信度角色（2026-12-02 用户定版）**：执行顺序固定为
  **矢量图形参数解析→自支持先验核验**。断层接触与五类专属线形语义首先只由矢量几何、
  线形及图形参数产生，地质先验不得参与补造；完成解析后，形式化图面/地质先验再核验
  地质界线性质、发现和标识矛盾，并构成置信度评价依据，相当于基于规则的专家判读。
  该先验不是独立地质真值或绕过证据门槛的赋义通道。严格断层重叠、专属线形和单实线两侧实体仍决定相应
  候选能否成为产品语义。阶段二本质上是把地质专家经验规则化的**地质语义判别解析器**，
  而非简单静态码表：消费阶段一图形结果与原生地质关系，执行语义判别、一致性核验、
  矛盾标识和置信度评价，相当于基于规则的专家判读。
  先验与直接证据一致时作validation，相异时保留反证并进入review/
  conflict及S×I×F评价；反例未决降信，硬违反进冲突账。code_prior建议即使非空也不是
  resolved终态，且排除出GZBD独立MLE样本。置信度不是独立地质准确率或校准概率。
- **研究评价分账（2026-11-27）**：`semantics/evaluation.py` 将运行指标与独立金标准准确率严格分开。
  resolved覆盖率、人工介入率、证据引用和产品计数属于operational，不得称为地质准确率；
  独立concrete gold下才计算coverage、selective risk、resolved precision、abstention与混淆矩阵。
  pending/review中的语义建议不计作可靠终态；空gold、重复决策、gold缺决策和cohort不一致必须fail closed。
  既有human overlay不得无防泄漏协议复用为测试真值。规则/消融对比使用`decision_changes`保持同一要素队列。
- **专家A断层盲标分轴评价（2026-11-29）**：`expert_A_faults.xlsx` 40项已按既有私有键冻结，原文SHA=4b1d204f…585fcc。确定性/韧性/隐伏不得混入faultType：结构类型仅18项，确定性21项，韧性3项，隐伏1项，活动0项。当前v2结构结果9一致/0相反/9弃权，coverage=50%、resolved precision=100%；排除2项疑似推覆为9/16一致、7弃权；确定性21/21一致。v1曾把系统“推测断层”与专家“推测逆断层”误计2个结构错误，v2将通用/确定性/隐伏/活动专用标签在该轴记弃权；v1保留，修正史不得隐藏。无独立deformationStyle/隐伏预测不评分。K44已参与开发，结果是单专家一致性而非纯净留出或普遍真理。金标准未写入被评价生产根；后续产品修订必须另起post-evaluation版本。详见 `adjudications/K44C002004/expert_A_faults_20261129/`。
- **Contact人工语义与源质量分账（2026-12-06专家A裁定产品化）**：`semantic_overrides`的显式逐要素
  人工语义必须跳过后续码级MLE继承，不得被码级标签覆盖或回填。`status=confirmed_cartographic_error`
  且`semantic`非空时，地质类型与编图错误同时成立，source=human_ruling、relation=confirmed_cartographic_error；
  若仅确认编图错误而未给类型，则semantic为空、status=unresolved、review_required=False，源质量confirmed但
  contactType仍unknown，原线形／码级建议仅留审计，不得转成推测或脉动等终态。空gold_usable不自动变成金标准。
  K45C002004工作簿SHA=`e47b70c7…66ace1`的32条裁定中，3条平行不整合、12条岩性过渡渐变界线、
  000600侵入接触＋编图遗留错误、001806角度不整合，其余15条仅确认编图错误并保持unknown；GZBD转为
  1436 resolved／136 review／126 unresolved，nil contactType=262，confirmed源缺陷16条，非目标DecisionRecord
  零变化。该批为解盲post-evaluation生产裁定，不计算独立准确率或评分者间一致性。
- **GZBD六类证据硬门槛（2026-12-02 用户定版）**：
  断层接触仅由与断层的严格空间重叠支持（`exact_shared` 或 `tight_coincident`，覆盖率≥90%，
  tight路径不得越出2m包络），100m候选缓冲/近邻不算。自动解析必须先核验该重叠；
  确认即落断层接触并短路，不再进入其他接触关系解析，只有排除断层接触后才进入五类线形、
  自支持和其他接触类型判断；gzbd标定与DecisionStore融合均执行同一优先级。
  角度不整合须实线+平行点线
  （现视觉族别名`实线+侧点串`），平行不整合须实线+平行虚线（别名`实线+平行断线`），
  推测地质界线（产品`推测界线`）须虚线（`纯虚线`），岩相界线（产品`岩相接触`）须点线，
  脉动接触（产品`脉动接触界线`）须短线与点相间虚点线（`点-短线相间线`）。
  两侧单元、时序、码级MLE/先验和人工语义建议不得替代上述证据；带守卫且语义匹配的
  图形库注册解码属于有效线形解析。缺证时 `semantic=""`、未决并review，原建议留在
  self_support/graphic/note，不得静默消隐。单实线候选集不得再含角度/平行不整合。
  DecisionRecord须复核CSV重叠数值并保存`fault_overlap:*`与FBA003匹配引用。
  **单实线三类语境门槛**：整合接触、第四系界线和水体界线（产品`水体边界`）均须单实线，
  并由两侧实体证据区分。整合/第四系要求 `_boundary_sides.csv` 左右探针均非空且命中
  “单实线两侧单元规则”（显式人工核实时仍须有两侧实体）；水体要求属性明确的水体轮廓
  核验+至少一侧相邻陆域单元，水体面元本身作为另一侧实体。空侧、未知侧、只有原生码或
  只有线型不得赋终态，side语义必须与产品一致；合格记录保存`_boundary_sides.csv#idx`。
- **顶点安全法向射线探针（2026-12-05用户裁定产品化）**：`calibrate/side_probes.py` 先在0.25 m内锚定唯一平行面元边界，再剔除距线顶点/端点或面元顶点≤1 m的站位，最后沿左右法向读取最长250 m射线的第一个非空区间；禁止用40 m外命中覆盖窄岩脉，禁止把尖端双外侧命中解释为同一单元。无锚点、等距异锚、非平行竞争切线、顶点/尖端和退化首区间均fail closed。`_boundary_probe_stations.csv`逐站位保存锚点、顶点距离、首区间和原生引用，并进入epoch；`_boundary_sides.csv`只汇总合格站位，DecisionStore需左右各≥1个有效命中才确认侧实体证据。两侧同名同码不单独证明整合接触。岩脉精确共线保留既有通道，但第四系/角度不整合为硬反证；0.1 m近距岩脉边界仅作较弱证据，须另有严格“侵入接触”时序语境才可出站，宿主并列不得赋义。K46已参与本轮修复，修订结果不得称独立盲测。详见`docs/side_probes.md`。
- **标定—转换分层（2026-12-04 用户定版）**：地质解析和专家规则只服务prepare阶段的
  codebook标定；标定冻结后，MapGIS→GeoSciML必须严格执行codebook `decision_products`，
  不得在convert重新判读或用L1 `sem_label`否决已有投影。有效非零几何的unresolved对象必须
  保留为空语义/unknown，原生码只能作显示标签，不能因空标签被过滤；转换与镜像均用
  `semantic_from_decision()`判断断层/非地质重复，审计建议不得触发skip。合法excluded、确认的
  非地质对象及既有零长度规则仍显式分账。K45原91段空标签未决界线已恢复，GZBD=11的98段
  现98/98以unknown保留、0段继承侵入接触；K44重放DecisionRecord零变化。详见
  `artifacts/codebook_first_20261204/`。
- **L1辅助产物解析与缺失留痕（2026-12-09）**：`semantics/materialize.py`解析
  `entities_csv/assoc_csv/anomaly_csv`时声明文件优先；旧profile文件名缺席时，按图幅别名→
  图幅代码回退到entities/auxchain当前生成的`fault_entities_<key>.csv/fault_aux_<key>.csv/
  _fault_aux_anomalies_<key>.csv`，不得把旧`fault_aux_point_association.csv`缺席静默物化为
  0个测量点。`l1_manifest.json`的`auxiliary_sources`保存声明、有序候选、实际路径、
  `fallback_used`和`missing`，多路径不得任意猜测。首段基线物化与auxchain后终态物化分阶段，
  以终态manifest为准。工程回退不改变地质语义规则，旧A03/A17/A23画像差异继续分账。
- **单元对条件继承（2026-12-09用户指出整幅统计价值）**：`codebook.conditional_unit_pair_products`
  可对`unresolved_unconformity_subtype`使用同单元对的直接视觉姊妹段作条件继承。donor必须
  `status=resolved`、无review/conflict、`source=visual_semantics`且具有相符的角度/平行不整合
  专属线形；语义并列、混合来源、目标已直接已决均不得继承。产品保存单元对、donor IDs、
  decision_hashes、evidence_refs、sample_n/top_share和`thin_evidence(n<10)`，转换时按root和
  store哈希重算核验，继承结果永不回到MLE或直接DecisionRecord。A31不得再用原生码
  条目校验条件产品，须单独核对条件注册表语义、donor数量/哈希/引用、top_share和薄证据标签。
  它不是本段直接线形识别，
  原生码冲突与本段缺线形继续保留。单实线未决候选文本不得排除条件继承。库尔干J1sh×ChA.
  直接视觉分布为2/2角度不整合，000341/000308由此继承角度不整合（n=2薄证据），不再由
  GZBD=01多数类继承整合接触；这是整幅条件证据产品，不是独立地质准确率证明。
- **确定性证据蕴含总原则（2026-12-04 用户定版）**：只有证据集能够蕴含结论时才允许进入
  确定性产品；时代秩、命中次数、统计多数类、中位数、评分和经验阈值只能筛查或排序复核，
  不得制造先后、方向、接触类型或侧别。未知、重叠、父子包含、并列与冲突必须fail closed，
  不得用默认值、跨代平均值或“并列取老者”强行唯一化。包级 `temporal.py` 统一严格区间关系，
  GZBD普通时代派生年轻侧与GZEEB老盖新/新盖老均消费同一原则；同系跨统并层码仅走下条
  独立通道。建议型标签不得resolved出站，
  GZBD review可保留建议但 `product_semantic=""`，不得进入GeoSciML终态。渲染缺方向不得默认
  left或绘制不整合副线，断层齿/短刺只接受显式side、不得从年龄推断盘侧；正式GeoPDF遇缺方向
  或被抑制侧向符号必须拒绝认证。A28核验resolved建议产品和review具体产品均为0，A07将空产品
  review计入显式弃权。详见 `docs/evidence_determinism.md` 与
  `../artifacts/deterministic_evidence_20261204/`；工程重放不等于独立地质准确率。
- **产状 review 候选与正式产品分账（2026-12-12）**：GZBBGA 与 GZBD 同样执行
  `status=review → product_semantic=""`。未注册或未决 Subgraph 不得由变质岩/侵入岩宿主、
  空码拟合或 `code_prior` 获得片理、片麻理、面理等具体 GeoSciML 终态；候选仅保留在
  DecisionRecord/segment_semantic 供裁定，`product_basis=unresolved`、`specific_semantic=""`。
  “拟合提案待裁定/未裁定”不是人工裁定，不得进入 `adjudicated/verified` 置信封顶；
  无 resolved 图形时按 `unassessed` 留痕并保留反例开放。未获明确裁定的形态继续保持 unknown，
  不得猜测其他具体产状类型。
- **褶皱枢纽线状产状（2026-12-12 用户裁定）**：mapgis2shp 原生 Subgraph 是产状语义第一道
  信息源，必须在宿主规则前解码。长主轴＋内部相交开放弧线＋端部三角的通用几何形态解析为
  `fold_hinge_arc_arrow → 褶皱枢纽产状`，真实 Subgraph 1273 已核验指纹并注册；不得按图幅、
  CHFCAC 或 symbol_no 写生产特例。其初始方向向东（方位90°），MapGIS 角度逆时针，
  `trend=(90-native_ccw_angle)%360`；CHFCAC=000335 的 angle=220.319168°，故 trend=229.680832°，
  原生 GZBBAC=140°只留对账，派生 L1 不反写原生。褶皱枢纽是线状测量，以 `gsmle:Lineation`
  的 trend/plunge 出站，不借用 Foliation/schistosity；CGI lineationType 未核实时保持 unknown。
  平面走向⊥倾向质量门、变质岩片理/片麻理宿主规则及平面混标拟合不得覆盖该线状图形直判。
  裁定档案为 `../adjudications/J46C001002/attitude_symbol_1273.json`。
- **原生视觉最大化与自支持纠错（2026-12-09用户定版）**：mapgis2shp忠实渲染及真实
  LINESTY几何是第一视觉证据，侧点串/平行断线法向结合原生Y系数可直接提供年轻侧；无独立
  时代反证时标`native_only`，与严格时代区间或泛化时代秩序同向时记互证。原生图面也可能错，
  `apply_younger_side_evidence()`必须用独立自支持证据审计、标识并纠正派生方向：反向时产品
  采用自支持方向，状态`corrected_native_direction`，在`_gzbd_younger_side_evidence.csv`
  保存原生侧、产品侧、冲突和指纹引用；原生线形、编码、几何及反证不得修改或删除，纠错段
  像素不相似是预期结果。`station_qualified_strict_directions()`只用无异常且唯一命中的站位，
  空/多码站位作歧义排除但保留原记录；每侧singleton码必须各自唯一一致后才比较严格时代，
  禁止侧内取最年轻单元或多数票。`apply_station_unconformity_guards()`复用同一显著间断判据，
  单实线整合建议被站位显著间断反证时转为不整合族复核，写`_gzbd_station_unconformity_guards.csv`，
  不得猜角度/平行细分；DecisionRecord未决与codebook_fallback继承及冲突必须分账。
  图形配置按别名→图幅代码查找，禁止`kurgan`静默跳过
  `graphic_semantics_J43C001002.json`。`composite_stage_age_order()`仅将同系、升序并层码按`X1<X1-2<X2`
  用于独立younger_side，不修改严格区间、接触类型、侵入时序或GZEEB规则，普通C/C2、跨代/
  倒序、岩浆岩前缀、同秩和未知不命中。K44无精确单元对裁定册双根形成536条方向证据：
  156互证、10原生直接、347无原生通道、23自支持纠错，69条命中并层码泛化；站位自支持另恢复
  192条缺方向时代证据。CHFCAC=001175保留右侧C2y并登记原生左侧纠错，全幅未决方向14→0。
  库尔干000032右侧5个J1sh singleton站位、2个混合站位歧义排除，左侧均为ChA.，严格时代
  据此纠正原生左侧点串为右侧J1sh，无图幅/要素ID production特例；整幅A23旧横幅画像0/3
  仍FAIL单列。完整回归797 passed/1 skipped。工程重放不是独立盲测或准确率证明。
- **证据已决子集MLE（2026-12-04 用户定版）**：GZBD/GZEEB的码级MLE只允许
  `status=resolved`、语义非空、有`evidence_refs`、无未关闭review且无开放`conflict_refs`的
  逐要素记录，并采用`self_support/visual_semantics/human_ruling`来源允许集；code_prior/
  code_signature/registry及未声明来源不得入样。人工裁定仅在已决、可追溯、无冲突时入样，
  并以source_distribution和human_ruling_count单列，不与算法输出静默混合。未决和review不进分子或MLE分母。codebook必须并列保存
  native_total、resolved_coverage、唯一`excluded_total`及可重叠排除原因，并标明
  `conditional_label_distribution_on_evidence_resolved`和`statistical_independence_claim=False`；
  排除原因不得相加，置信文字用“已决条件频率/已决薄样本”，不得称强证或独立样本。
  已决子集100%一致性不得称为全码准确率或校准概率，也不得回填未决段。当前K45 GZBD=11
  为59 resolved/98 unresolved，MLE仅59段；K44 GZEEB MLE=65段，排除3条review且最高票标签不变。
  轴级入样若需区分faultType/level等，必须先有显式轴级status和证据引用，不能从全局review猜轴已决。
- **侵入—地层时代精度闸（2026-12-03 用户定版）**：石炭纪花岗岩等QDUECD属性可确认侵入岩属性，
  但侵入岩单元不自动等于侵入接触。时代比较必须按区间核验，只有一侧全部时代区间严格晚于另一侧
  才可判侵入或覆盖式角度不整合及其普通年轻侧；同系并层码方向只按上条独立通道处理。
  `C`与`C2`、`P`与`P1/P2`是父子包含关系，跨代区间重叠、
  时代未知或不可界定均须fail closed，禁止把粗/细时代码的数值秩差当时序证据。空标定结果且无视觉
  候选时不得由原生码或码级MLE生成替代code_prior语义。K45 CHFCAC=000323的`γC`花岗岩×`C2qj2`
  祁家沟组第二段因此保持空语义、未决且无年轻侧；通用修复撤销本幅85条无依据角度建议，并将33条
  旧resolved侵入接触降为未决，属于覆盖率收紧而非准确率提升。详见
  `artifacts/K45C001004_age_interval_failclosed_v3_20261203/`。
- **地质单元代号—名称—层类联合时代解析（2026-12-07用户定版）**：`temporal.resolve_unit_age()`
  统一读取`code/QDUECC、name/QDUECD、layer/layer_role`及可选`lith/QDUEAQ`，分别计算完整码、尾部有效时代码
  与名称时代；仅相容时采用，码名层类不闭合则空区间fail closed。岩浆岩与松散第四系分轴，
  `is_quaternary_loose_unit()`不得只凭`age_rank>=1300`或码首Q判定。K45 QλP1原生名称为二叠纪潜流纹岩、
  层类侵入岩，必须采用相容的尾部P1/701而非码首Q/1300；全幅287面元仅此1例覆盖，其他无未决冲突。
  无人工裁定重放仅feature509证据变化，第四系伪建议消失、114→113冲突，MLE分布不变，000107/134记录不变。
  详见`docs/geologic_unit_age_resolution.md`与`artifacts/K45C001004_robust_unit_age_final_20261207/`。
- **显著沉积间断先于单实线整合语境（2026-12-06专家A确认C042）**：`solid_side_contact_rule()`
  在两侧均为地层且`_significant_age_gap_units()`为真时，必须先返回`不整合接触`并进入间断通则，
  不得被前面的单实线“整合接触”分支提前截获。间断只排除整合，不自动细分角度／平行；
  `enforce_contact_evidence()`仅允许受守卫的角度／平行线形细化，其他线形不得覆盖间断族级。
  无独立专属线形时DecisionRecord保持`semantic=""`、`status=unresolved`、
  `relation=unresolved_unconformity_subtype`，自支持字段保留原建议，禁止码级整合先验覆盖间断。
  K45C001004 C042（feature408，N2p葡萄沟组×C2q奇尔古斯套组）严格时代差600、显著间断=True，
  原resolved整合由此回退unknown；共17条同路径回退，其他语义不混入。最终双根重放通过、原生不变，
  属于开发可见图幅的规则修复，不是独立盲测准确率。
- **跨时代并置代号完整区间与秩覆盖（2026-12-13修复）**：侵入岩岩性/岩体代号在前、时代代号在后；
  地层时代代号在前，后续字母可能是组名或成因后缀，禁止全文扫描混用两类规则。
  `P3T1g`是同一单元上二叠统至下三叠统，
  `E3N1t`是渐新统至中新统；`temporal._age_code_evidence()`必须保留全部连续、带明确阶段码的时代段，
  不得截成首个时代。`unit_age_ranks()/unit_age_ranks_of()`提供完整秩集合，GZBD显著间断的
  `_missing_stage_gap()`不得再只消费单一显示秩。`P3T1×E3N1`严格秩差302；实际`P3T1…×T2-3…`、
  `E3N1t×N2p`秩差1且不缺整统，旧99为解析伪间断。`E1tz+E2b×N2p`秩差100，仍因缺E3/N1显著。
  `+`组合须至少两个成员具有时代前缀才逐成员展开，未知成员fail closed；`(Qp3-Qh)eol+pl`的pl是成因后缀，
  `Pt1K`末尾K是单元后缀，均不得当时代串码；QλP1继续走名称/层类/尾部P1分轴规则。
  `G4C_ABLATE=cross_era`只恢复旧前缀区间和单标量秩用于同版本对照，默认关闭。
  序号秩不是Ma；修复不自动细分角度/平行不整合，不覆盖原专家登记，开发图幅重放不等于独立准确率。
- **Contact 原生10/14与已挣得语义分账（2026-11-26）**：`skip_fault/skip_nongeologic` 只剔除
  已确认的断层接触重复或冰雪界线，不得把已挣得侵入接触等其他地质接触语义一并丢弃；
  显式未决段继续保留 unknown。括号归一化后按基类“断层接触”判重，DecisionStore与镜像同构。
  M45C004002 C07–C18侵入接触不得因原生GZBD=10而消失。
- **岩脉面元边界自支持（2026-11-27用户教授的分析逻辑）**：排除真实断层精确重合后，
  地质界线与侵入岩图层中 `QDUECD` 明示“岩脉／脉岩”（如酸性岩脉）的面元边界精确共享
  ≥90%且共享长度>0，直接支持侵入接触，`source=self_support`，不得登记成逐段human_ruling。
  普通侵入体不因层名触发；Point/MultiPoint零长度接触、低覆盖和普通近邻均不算。
  独立时序已证明的晚期地层覆盖早期侵入岩仍优先判角度不整合。2026-12-04起该规则在排除
  严格断层重合后对全部原生码调用，不再限GZBD=10；决定性角度不整合线形仍优先，禁止按图幅/
  编号写特例。K45由此恢复31段100%岩脉边界记录，K44另有4段同规则变化；低覆盖段仍未决。
  原生编码反证继续保留。M45C004002 C19/seg73的QDUECD=酸性岩脉、CHFCAC=000011、边界共享100%在案；
  窄探针越过岩脉不得抹掉该直接边界证据。
- **实体归组线形硬约束（2026-11-25 用户定版）**：`union()` 的 L1 同名、L2/L3 自动链接及 L5 人工归并
  均要求 `linetype + 有效 aux_linetype` 完全一致；`aux_flag≠0` 时辅助线形按原生规则归零。
  名称、通用 GZEEB 与人工裁定不得越过该约束；线宽属于独立级别轴，不参与线形一致性比较。
  原生WL归组读取必须保留 `linetype + aux_linetype + aux_flag`，禁止用 `graphic=False` 裁列；
  缺列或空值必须fail closed（合法空图层除外），不得把空签名当成线形一致。K44C001003旧F014在案。
- **断层视觉轴（2026-11-21 用户裁定）**：原生宽度0.3/0.5/0.8分别为一级/二级/三级；
  虚线=推测断层，实线+三角面=推覆断层（产品受控词“推覆体边界”），
  实线+垂直短线=复活断层；单实线的具体结构类型保持多义。线宽级别与断层类型分轴，
  三角齿侧/短刺侧不得直接解释为断层倾向；图形—属性张力进入质量候选账，不称为FAIL。
- **走滑钩子图形态硬门槛（2026-12-05用户定版）**：任何点符号进入钩池前必须由Subgraph实际解码，且每个成员均为`hook_component/hook_glyph`；1397闭合三角形及其他`closed_marker/complex/strike_dip/double_tick/single_stroke/empty`不得入池。缺库、缺分类、解码失败和注册钩族均不得绕过自动形态闸，特殊人工裁定另走human_ruling。排除写入`_fault_hooks_shape_excluded_<key>.csv`并进入epoch；098线层钩只由lineaux消费真实折线几何。K46旧10条1397空间配对全部排除，原生51点不变；A23旧冲突消失、A24不再含其左右行记录。000002/000004删除错误左行票后由间接压性+倾角逐为逆断层，但没有直接逆产状，仍属待专家复核的新增已决，不得称准确率提升。详见`docs/hook_shape_gate.md`。
- **GZEAB完整名称证据（2026-12-05补全）**：`LDZOFBA003.WL:GZEAB`是断层名称属性，不等同GZEEB结构编码。通用词形同义归一包含`逆断裂→逆断层`、`正断裂→正断层`，并继续保留完整复合分量与名称绝对优先规则。DecisionRecord名称优先时必须追加`LDZOFBA003.WL:GZEAB#<feature_id>`直接证据引用，不得以压性＋倾角等间接票冒充名称证据。K46的000002/000004现由名称明确支持逆断层，1397钩池仍为0；工程通过不等于独立准确率。
- **GZECE倾角仅作参考（2026-12-05用户定版）**：倾角不是断层性质证据，禁止投正/逆/推覆或其他性质票，也不得因经验区间重叠或超域生成“歧义/矛盾”及A23冲突。原生GZECE保留作观测与参考；无属性性质语义、无合法产状/性质点佐证时保留unresolved/断层泛称。K46的000007/000013/000017票仓已清空；000025删除倾角逆票后因逆2×走滑2收紧为断层泛称。当前24 resolved/30 unresolved，工程通过不等于独立准确率。
- **GZELD仅作参考（2026-12-05用户定版）**：原生运动学/力学码只保留解码注记，禁止压性→逆、张性→正、左右行→走滑等性质投票，也不得升级verified/证据数或制造冲突。GZEAB名称、合法产状/性质组合和其他直接证据不受影响。K46最终16 resolved（均逆）/38 unresolved，均有名称或合法组合；9条仅靠GZELD的旧已决回泛称，000025由合法逆组合独立恢复。K45为6 resolved/40 unresolved。工程通过和覆盖率收紧不等于独立准确率。
- **GZEEB性质证据优先级（2026-12-02 用户定版）**：执行顺序为
  **原生矢量图形参数与属性数据解析→自支持专家规则核验**。阶段一只用原生线形、属性性质
  声明、合法正/逆产状组合和性质辅助点形成段级性质；图幅registry、码级MLE、时代期望等
  地质先验不得参与补造或回填。阶段二把专家经验规则化，用于核验断层性质、发现与标识矛盾，
  并进入S×I×F置信度评价，相当于基于规则的专家判读，但不把自身作为独立验证者。
  断层性质由属性字段中的明确性质声明、
  线形、正/逆断层产状和性质辅助点共同判别；完整属性性质语义（尤其GZEAB完整名称及全部
  分量）具有最高优先级，不是普通+2票。正/逆产状只用于正/逆性质，孤点或非法组合不得投票。
  单实线+附属三角面是逆冲推覆的必要线形，复活断层必须有实线+垂直短线；名称、码级MLE、
  低倾角、新老关系和其他线形均不得绕过。虚线是推测的直接视觉依据；覆盖等独立证据形成的
  推测确定性必须与线形证据分账，不得伪装成虚线支持或独立地质真值。普通单实线不直接定正逆，
  未注册码级统计和相反证据保持review/未决，不强行赋义。**特殊线形回退复核**：
  活动/推覆/复活门在拒绝主语义后，任何fallback也必须重新通过全部相关线形闸；
  不得由推覆或复活回退恢复无支持的活动、推覆或复活，冲突引用按被拒绝通道分别留账。
  非受限回退（如合法正/逆产状）仍可保留review，支持明确的活动回退才允许活动语义。
- **断层冲突人工关闭与冻结绑定（2026-12-05专家A裁定产品化）**：`fault_conflict_adjudications_<key>.json`
  的`status=adjudicated`只关闭匹配的pending冲突，原`issue/evidence`以`prior_issue`和合并证据保留，
  不得删除原生码或反证；人工override若已使新轮不再生成活动冲突，只有同时具备冻结
  `prior_issue/prior_evidence/baseline_decision_hash/adjudication_ref`才可追加archive-only历史，
  缺绑定的陈旧段号必须fail closed。逐要素`fault_type_overrides`的DecisionRecord必须追加实际
  override文件引用。K45C002004专家A于2026-12-05确认14条右行证据可信，在独立post-evaluation根
  接受14条右型走滑断层／右行；其他DecisionRecord语义状态零变化，14条A23由pending转adjudicated，
  其余7条码级注册表pending保留。这是14条faultType/movementSense的单专家post-evaluation裁定，
  不改冻结首轮、不扩展为全幅或其他轴金标准，也不构成独立盲测准确率。
- **GZEEB走滑父类不带方向（2026-12-06专家A裁定）**：仅当图幅`fault_semantics_<key>.json`
  显式声明`semantic=走滑断层、direction_semantics=none_at_code_level`及
  `segment_refinement_policy=preserve_directional_evidence`时，码级只确定走滑父类；合法段级左／右行
  是相容细化，必须保留，不得被码级泛称覆盖或制造冲突。无段级方向者可由该人工码级裁定落
  `semantic=走滑断层、source=human_ruling、relation=code_level_parent_ruling`，movementSense仍unknown；
  这些码级父类记录排除出段级MLE，不能循环进入码级分布。显式无方向裁定也豁免旧“走滑族缺旋向”
  pending，普通走滑泛称未作该声明时原复核不变。GZEEB拟合码键统一`_norm_code`，禁止`11`与`11 `并行。
  K45C002004原30左／14右和全部251条movementSense保持不变，7条无方向段转走滑泛称，GZEEB为
  71 resolved／180 unresolved；码级有效语义=走滑断层，30/44左行MLE仅保留为历史proposal，A23开放0，
  注册表待裁7→6组，12个倾角不变。本规则是图幅级人工裁定，不得推广为全局GZEEB=11码义。
- **产状组合的精确弧长投影（2026-12-02 用户定位渲染缺陷）**：a-b-a/a-b 的两个 a 是组合语义符号，
  在真实 b 垂足两侧沿断层等距布置，并非复写原生 a 点位置。`draw_fault_measure_points()` 必须
  用 Shapely `LineString.project()` 精确求 b 弧长，再执行±700 m布局；禁止用101点最近采样代替，
  否则会造成一侧过近和视觉不对称。不得把精确投影改成按原生 a 位置绘制。C7 的计数/垂足一致
  不等于锚点对称性验收，须另行检查实际锚点、侧别和像素距离。K45 F005 修复后左右约16.27/16.28 px。
- **穹隆与褶皱profile分轴（2026-12-02 用户定版）**：穹隆不能按背斜轴处理，闭合形态与
  `anticline/syncline` 不得混为同一语义轴。`render_fold_layer()` 只允许已决且开放的背斜/
  向斜进入透镜与方向箭头分支；`pending` 不得借“非向斜”或原生码回退默认背斜，闭合几何
  即使带有已决profile也不得套用开放轴符号。两者均保留原生中性线、零透镜、零方向箭头，
  并在 `render_evidence.folds` 留账；不得用中性虚线暗示推测。K45 CHFCAC=000008 的
  `穹隆+49顶点闭合环+linetype118` 是通用闸的实证，不是逐编号特例；同码000009为开放背斜、
  线型65，故GZCE=25不得一码赋义。该渲染修复不改GML/Lite的pending，也不自动补dome或anticline。
  **逐要素褶皱轴裁定**：`data/fold_axis_adjudications_<key>.json` 以原生CHFCAC绑定semantic、
  profile、fold_axis角色和开/闭几何，经 `_fold_calibration` 写入Codebook `fold_products`；
  human_ruling不得进入同码code_prior分布。`fold_semantic()` 消费时核验原生码、名称和几何闭合，
  缺产品或不一致必须失败；开放轴人工裁定不得绑定闭合几何。K45 000009经用户确认为
  `二十九团煤矿背斜H14` 的开放褶皱轴，单独出站anticline；同码000008仍pending+闭合中性线，
  码级GZCE=25保持空语义。K45 CHFCAC=000001另于2026-12-04经用户确认为向斜，
  原生000610/000611褶皱辅助箭头同轴两翼相向、垂足弧位差0.378m且指向轴内残差2.647°/5.762°；
  仅fold_products["000001"]落向斜/syncline/human_ruling，GZCE=12码级仍空，同码000042
  “宽沟短轴向斜”继续pending。fold_products以原生CHFCAC为键，不是_src_id。
  **褶皱辅助通用解析（2026-12-04产品化）**：`calibrate/fold_aux.py`只消费开放轴与同轴两翼
  1894箭头对，要求相反侧、弧位差≤100m、距轴20–1000m、长度比≤1.5、倾向—轴≥70°、
  内/外残差≤45°；双内指=向斜、双外指=背斜。宿主并列、同点重复配对、混合方向、类型冲突和
  闭合几何fail closed；人工裁定优先，辅助与码义冲突不保留码义终态。辅助新增类型只进
  fold_products，GZCE码级分布只消费原code_prior，不能全局回填。K45自动33对/30轴，
  28轴与原码义一致（14背斜+14向斜），新增000001/000042向斜，GZCE=12仍空；K44无箭头、
  产品不变，回归643项。参数为开发图幅初始规则，仍需独立图幅冻结复评，详见docs/fold_auxiliary.md。
  fold_products是Codebook标定产品，不冒充DecisionRecord域。
  **C8褶皱渲染闸**：`check_fold_render_consistency()` 必须同时核验L1/Lite几何多重集、
  profile、pending/闭合状态和实际渲染分支；pending或闭合图形出现开放轴透镜/方向箭头即FAIL。
  多部件LineString按唯一feature_id验收，几何多重集支持MultiLineString，不以证据行数误判。
- **活动断层线形硬门槛（2026-12-02 用户定版）**：活动断层必须有明确的活动性样式支持；
  仅接受受守卫的 `graphic_semantic=活动断层` 或已解析且 resolved 的活动断层视觉语义。
  单实线不能支持活动断层；脉动接触表达、其他无关线形和 `not_registered` 也不能替代。
  第四系切割、Q-地层边界重合、码级 MLE 和既有活动票仓只保留为证据，不得绕过该门槛赋义。
  不满足时 `semantic=""、status=unresolved、review_required=True`，排除出 MLE；原生码、线形、
  票仓与检查文本保留，decision_hash 据实重算。该规则是通用闸控，不得按 CHFCAC 或图幅编号写特例。
- **断层区间倾角（2026-11-23 用户定版）**：断层倾角注记可为范围而非固定值；
  `40～35` 表示区间，规范化为 `dip=35、dip_hi=40`，原生 `dip_raw=40～35` 保留，
  不得拒判、取均值或任选端点。配对 GZECE 佐证使用到区间的距离；GML 用
  `GSML_QuantityRange(lower=35, upper=40)`，Lite/语义渲染显示 `35–40`。
  非法或超出 `[0,90]` 的文本仍保留不可解析异常。
- **推覆段 GZECE 参考口径（2026-11-24 用户定版）**：原生段 `GZECE` 超出推覆倾角期望 `[0,35]°`
  只作参考，不得据此生成 A23 pending/confirmed 冲突；名称绝对优先与其他独立辅助证据分账不变。
  倾角参考注记和既有投票可保留，但不得把“超域”自动定性为编图矛盾。
- **推覆新老关系的地层资格（2026-11-26 用户定版）**：松散第四系覆盖不是严格地层，
  不得与基岩组成推覆“老盖新/新盖老”证据；相关探针剔除松散第四系和未知时代，
  证据不足时不得生成正反两种新老结论。半固结基岩例外沿用图幅 priors（如 Qp1X），
  没有数值时代仍不比较。J43C001002 F117/seg300 的 Qp3pal×D2kz 原新盖老候选因此撤销，
  但实线+三角齿与推覆体边界语义不变；虚线仅为非强制制图备注，不改原生线形或推测状态。
- **产状 R1'/R2' 同源去重（2026-11-26 用户确认）**：同一点在 Mz/Cz 地层宿主中使用片理产状，
  同时命中两条规则时只登记一个 R1' 主裁定项，R2'适用范围写入同一理由，不重复计数；
  非 R1'覆盖范围的独立 R2'仍保留。`_attitude_anomalies.csv` 是违反/审查账，理由中的“允许于”
  是适用条件，不得仅凭该字样把违反项降为参考提示；单元混标聚合视图另行保留。
- **产状空间位置错误（2026-11-26 用户定版）**：确认位置错误不等于判定产状码错误，
  不得擅自移动点或猜正确宿主。逐点裁定写入 `data/attitude_cartographic_errors.json`，
  L0/L1保留原生点、码和角度并标 `status=excluded`，GML/Lite不发射；DecisionRecord落
  `source=human_ruling、relation=confirmed_cartographic_error`，源质量计入confirmed。
  错误宿主持有仅作反证，不参与R1'/R2'/R4'、单元混标或宿主拟合；J43C001002 idx178与idx282在案，
  其派生A03/A05混标随剔除消失，其他单元混标不得连带删除。
- **产状原生数据结构缺陷（2026-11-26 用户定版）**：缺倾角等测量字段缺陷与空间位置错误分账，
  逐点登记 `data/attitude_data_quality_adjudications.json`。DecisionRecord落
  `source=human_ruling、relation=confirmed_data_structure_defect`，源质量计confirmed；
  点位、产状类型和有效角度继续保留，缺失值不得按0或邻点补造，GML/Lite不得剔除有效点。
  仅经确认的点位生效，其他缺测点不得自动继承；K44C001003 idx32及另外15个经逐点核验的同类空值点在案，
  但单元混标不得因缺倾角确认而连带关闭。
- **产状单元混标裁定（2026-11-26 用户定版）**：允许混标必须按图幅＋单元登记于
  `data/attitude_unit_mix_overrides.json`，不得全局放宽。该允许集同时作用于异常册与置信度，
  禁止只删异常而保留默认降信。J43C001002 ChSt.赛图拉岩群允许层理/片理/片麻理混标，
  A04闭合；ChA.和其他单元不继承，原生码、符号、位置与产状不改。
  K44C001003的ChTB/ChTM/ChTz/JxKK/QbK亦经用户裁定允许层理/片理/片麻理混标，A17–A21闭合；
  缺倾角等独立数据质量降信不得借单元放宽恢复，idx154仍按missing_dip分账。
- **推覆体边界线形硬门槛（2026-11-25 用户定版）**：产品语义“推覆体边界”必须由原生线形支持，
  当前视觉通道须解析为“实线+三角齿”；旧CSV无视觉族时至少须有受守卫、带指纹的填充多边形线形。
  单实线上的名称、人工/注册码义、派生MLE、GZELD、GZECE低倾角、地层重复或老盖新均不得绕过；
  相关证据保留并登记，但先从推覆票仓/码级拟合排除，DecisionStore出站前再次闸控。
- **推覆×逆产状相容（2026-11-25 用户定版）**：推覆体边界与逆断层产状属于相容细化，
  不生成 A23 冲突；推覆×正产状、名称×相反走滑旋向等独立冲突仍须保留。
- **已核实产状与推覆-正分量（2026-11-25 用户定版）**：用户明确核实逆断层产状时，
  可解除正/逆并列并落 `semantic=逆断层、source=human_ruling`，原生张性反证仍分账。
  推覆三角齿线形与正断层产状同时经用户核实存在时，产品采用参数化
  `推覆体边界（正断层产状）`：推覆线形仍为主语义和线形硬门槛，正产状作为已核实分量保留，
  GeoSciML 映射 `thrust_fault`；不得强行二选一。该细化不等于把普通推覆×正全部宣布相容，
  未核实或原生独立反证仍须 pending/confirmed 分账。
- **断层运动性质证据（2026-11-21 用户裁定；名称优先于2026-11-24定版）**：走滑钩标识走滑运动，钩头指向所在盘
  运动方向，由钩头世界方向与所在盘共同判左行/右行；合法断层产状测量组合标识所属断层
  正/逆性质，孤立未组合点不得伪造运动语义。**断层名称的完整性质语义绝对优先**（显式逐要素
  人工裁定仍走独立通道）：右旋/左旋与正/逆/推覆共现时必须形成复合语义，不得只取第一关键词；
  名称不是普通+2票，派生码级MLE、图形和其他段级票仓不得覆盖名称，只能互证或登记冲突。
  名称/编码/辅助证据相异时保留反证和review，不自动改原码；`G4C_ABLATE=name`关闭名称优先通道。
  aux强组合2票、弱组合1票；同实体有独立强组合可恢复2票。**三联体必须用`segs`绑定成员垂足区间段，
  旧表至少绑定成员seg_idx；禁止实体级aux_verdict/n_triplets广播，孤箭头不得伪造运动语义。**
  unsupported/ambiguous成员必须在最终组合出站前留下降信注记，禁止“文字降信、票权不降”。`G4C_ABLATE=aux`须同时关闭正、逆两票。
  复活/活动专属核验由 `structural_self_support_branch()` 显式路由，不得被通用老盖新分支遮蔽。
  人工 `feature_negated_semantics` 独立于类别相容：即使泛称×细化compatible，明确否定仍须tension+review。
  GZEEB冻结记录必须保存own_segment_semantic、结构化票仓、aux票权/强弱/组合数、弱成员与名称核验引用。
- **带外a两阶段空间追索（2026-11-28用户定版）**：第一阶段先按原规则完成全部带内组合并逐条保留；
  第二阶段仅对 `dist_band_ok=out` 但非orphan的a，向尚未被占用的b追加弱组合，禁止替换、冲掉或稀释既有有效组合。
  带外组用 `spatial_nearest_outband[_ext]` 标识，票权1、weak，并在 `weak_aux_evidence` 保存 `dist_band_out`；
  orphan与主链强组合规则不变。K44C002004原47组逐条不变，仅追加6组弱组合在案。
  `G4C_ABLATE=outband` 必须只关闭带外追加通道（含后续长臂阶段）并完整恢复原47组，不得影响其他证据通道。
  **长臂第三阶段（2026-11-28用户定版；2026-11-29空缺位优化）**：按b的a位空缺处理，不再把“已占用”一律视为封闭。
  未组合b可新建a-b-a；已有a-b-a无空缺必须跳过；已有弱a-b仍有一个长臂补位，新a必须未使用、与原a同侧且位于b另一弧侧。
  所有情形要求同一断层实体（允许跨原生段）、b位于双a链弧位置之间，且每个a-b臂长≤`min(max(8000,0.5×断层实体长度),20000)`；
  a–a全点跨距仅留审计。弱组补位还要求既有臂≤8000m、新臂>8000m、双a高角度且候选在宿主内/跨宿主唯一，原判定和weak=1不变。
  **补位a可为带内或out，带内者须unique_support；不得以out定义孤立，也不得给带内补位者虚构dist_band_out。**
  跨段仅因局部间距>500m失判时，只对该失败臂回退到成员已有原生侧别；另一臂的独立侧别结果保留，两法冲突、退化、跨实体、缺侧别及b侧别不一致仍拒绝。
  未组合新建以 `spatial_nearest_outband_long_arm` 标识；弱组补位以 `weak_long_arm_augmentation` 标识。两者均保留out/歧义反证，
  `segs`按成员弧区间绑定，禁止实体级广播、替换既有成员或由弱升强。
  K44C002004在 `G4C_ABLATE=pair_override` 规则自证下，F018组合保持独立成立，并新增F008/a1+a236-b235与F007/a280+a274-b275；
  原53组逐条不变，仅GZEEB seg167/236/237决策变化。b235的1439m局部间距反证完整保留，目标段为236/237，不广播至seg238。
  `pair_override` 消融只用于规则自证，不撤销用户裁定原文件。最终全管线31/0/0、严格二遍不变、原生11/11哈希一致，回归483 passed/1 skipped。
  显式裁定组合和空间追索的 `span_m` 必须按图幅米制变换计算，禁止经纬度直接求欧氏距离。
  空缺位优化先后触发F005/a271+a272-b286（seg154）与F024/a94+a95-b289（seg146）弱a-b→弱a-b-a；两者均保持语义、票仓与weak=1。
  seg154/146分别只新增aux272:out或扩展b289弱说明并更新哈希，GML/Lite仅更新组合说明；a95带内且unique_support，不产生aux95:out。
  最终117个原生a=101组合+14普通未组合+2裁定非法；`augment_inband`消融包含弱补位并恢复更早基线，回归496 passed/1 skipped。
  **带内强a-b增补第四阶段（2026-11-29用户确认F049组合）**：仅对既有 `chain_extracted` 强a-b增补一个尚未使用的带内a，
  三点均须 `dist_band_ok=""`、方向支持唯一，同实体、双a同侧、b严格位于双a弧位之间、两条欧氏臂均≤8000m，且新判定与原判定一致；
  a–a全跨距只审计，带外/弱组合不得增补，等距多候选存疑不改组。来源为 `chain_augmented_inband_a_b_a`，保持strong=2。
  K44C002004 F049/a240+a241-b243与F001/a88+a89-b79合法升级，其余53组不变，仅GZEEB seg213由未决变逆断层；
  `G4C_ABLATE=augment_inband` 精确恢复基线55组和DecisionStore。该阶段单独验收时117个原生a=98组合+17普通未组合+2裁定非法，回归487 passed/1 skipped。
  **距离下限孤立a扩展臂增补第五阶段（2026-11-29用户确认000154+000182+000258）**：只处理低于经验下限的未使用a，
  宿主限无降信的强 `chain_extracted/spatial_nearest/spatial_nearest_ext` a-b；要求同实体、双a同侧、b严格居中、
  高角度≥70°、图面及链弧两臂均≤8000m且图面臂≥200m、新判定与原判定一致，候选在宿主内和跨宿主均唯一。
  来源 `lower_band_extended_augmentation`；原生out保存于 `pre_structural_dist_band`，既有strong=2不得稀释。
  K44C002004仅F003/a181+a257-b153（seg183）升级，其余54组及全部DecisionRecord不变；GML/Lite仅seg183说明a-b→a-b-a。
  `augment_inband`消融同时关闭第三阶段弱组补位、第四和第五阶段并恢复更早基线；该阶段单独验收时117个原生a=99组合+16普通未组合+2裁定非法，回归491 passed/1 skipped。
  **侧别噪声闸再确认（2026-11-29用户确认）**：保留20 m闸合理。F050/a100垂直距12.3 m，侧别必须保持unknown；
  名义几何−1侧仅作审计参考，不得据此与a101/b83自动成组；seg155继续unknown，码级正/逆1:1不得回填。
  **b82归属确认（2026-11-29用户确认）**：CHFCAC=000083不存在其他竞争断层归属，F024/seg146为最佳选择；
  `dist_band_ok=out`仅保留距离反证，不得解释为归属歧义。归属确认不自动解除臂长、b居中及同实体a组合门槛。
  **BB098韧性短线三联体（2026-11-29用户定版）**：三条近乎平行的短线成为一组，且与所属断层局部走向近45°，表征该断层为韧性断层。
  这是独立 `deformationStyle=ductile` 轴，不等同或覆盖正/逆 `faultType`。K44当前保守筛查得7组、5个宿主实体，8组负例保留；
  15°平行差、500m线长/间距、100m宿主距及45°±10°均为初始筛查参数，未跨幅标定，当前未写入生产产品。
  **韧性证据必须成对（2026-11-29用户补充）**：两个互不共享成员的合格三线组须位于同一宿主，单组不足。当前仅F014（C011+C012）与F033（C013+C014）形成两对；
  F058/C005、F043/C016、F042/C018保持不足。两对中心间距9631.146m/13472.016m如实留账；不覆盖faultType、不判左右行、未写入生产产品。
  **三线组用户裁定v1（2026-11-29）**：C005/C006/C011/C012/C013/C014/C015/C016/C017/C018/C019/C020合法，C022/C024/C029不符合三元组概念。
  三条短线长度大致相当、大致平行、与宿主大致45°；12组在F014/F032/F033/F042/F043/F058上形成6对，未配对合法组0。
  先前45°±10°仅为预审，不覆盖用户裁定；角度、长度比和反证保留，来源=human_ruling，不冒充自动阈值已泛化，生产产品未改。
  **BB098走滑钩识别（2026-11-29）**：复用 `glyph_features/classify_glyph` 的开放少顶点、60°–160°单弯规则，识别10条hook_glyph候选；
  F133/F119/F087/F058各有一对，F147/F036各一条。宿主距离和转向符号保留，空间配对不等于左右行证据，未自动赋运动方向或改生产产品。
  **单钩主杆—宿主平行规则（2026-11-29用户定版）**：单钩较长主杆须与所属断层局部走向近似平行，现行 `PAR_DEG=10°`；
  主杆平行可用于纠正纯最近距离归属，但多宿主平行仍需存疑。000001/000002对000044夹角4.45°/0.63°，对000045为83.66°/79.86°，
  故两者自支持归到CHFCAC=000044（seg43/F147）并形成钩对候选；不合并000045实体，不自动判左右行，原生与生产产品未改。
  **全量配对复核**：10/10钩均通过主杆平行，形成F058/F087/F119/F133/F147五对，未配对0；钩间距193.039–10023.897m留账，配对仍不等于左右行或独立地质证实。
  **历史线层通道复核（2026-11-29）**：`calibrate/lineaux.py` 已于2026-10-14按K46C001003用户裁定产品化，支持线层a对、b箭头、单件/拆画走滑钩、合成点、实体/GZEEB/GML接线；J44C004003另有幅级形状与配对裁定。隔离重放K46得69a+37b+42钩、J44得18a+16b+17钩，均与历史CSV逐行一致。
  K44C002004自身在2026-10-22已有10钩/5断层历史表；当前重放与11月独立5对审计的宿主实体/段逐项一致，除旧fault_id外各字段相同。旧模块的16个双短线候选均因非垂直归属拒绝产出，故近45°韧性三线组不能当作已支持的a/b；应在既有 `lineaux` 上增加独立 `deformationStyle` 轴，不另建平行解析器。
  原K44历史GML含5段走滑，当前11层隔离最终GML为0，说明现行链未携带098/lineaux产物。此次只验证lineaux解析器，不是完整管线或独立地质准确率验收；历史左右行仍标为算法输出，不冒充本次专家真值。详见 `artifacts/lineaux_history_replay_20261129/`。
  **098可选层生产接入（2026-11-29用户定版）**：`scope.py` 改为11项基础契约＋ `LDZOFBB098.WL` 可选语义扩展；存在即转换解析，缺失声明继续并清除陈旧 `_line_aux_synth/_line_aux_slip`，不得跨轮残留。增量L0必须逐原生文件检查存在性，不能只看mtime。正典顺序为首次entities→lineaux→auxchain→第二次entities（显式slip写回）→GZEEB；CLI增加 `lineaux`，epoch绑定098 L0、线层合成点/走滑及形状/配对裁定册。
  K44最终隔离根 `_k44c002004_bb098_integrated_final_20261129` 使用与55组基线相同的 `G4C_ABLATE=pair_override`：原生12/12哈希一致、原11层L0逐字节不变、55组和fault_aux逐字节不变；098无合法合成a/b，16个非垂直双短线候选均fail closed。10钩写回F147/F133/F119/F087/F058五实体，GML为sinistral3+dextral2，DecisionStore仅seg43/49/63/64/123由未决变为左/右型走滑断层，其余不变；GZEEB=68 resolved/166 unresolved。
  五段GZELD=109压性反证继续pending，A23待裁4→9；F058原no movement sense产状块与新增sinistral块分存。严格二遍31/0/0，回归501 passed/1 skipped。首轮漏设pair_override造成的seg199差异未验收，最终同配置重跑消除。双三联体deformationStyle仍未产品化。详见 `artifacts/fault_K44C002004_BB098_integration_20261129/`。
  **指定D盘原生目录复测（2026-11-29）**：直接读取 `D:\K44C002004新疆喀赞其\K44C002004\MAPGIS\JWD`，新隔离根 `_k44c002004_native_d_retest_20261129` 严格二遍31/0/0，DecisionStore SHA仍为47d83c…1495。与D:\新疆115副本结果相比，2586条决策、GML、9个Lite视图及4张核心CSV一致；JSON仅generated及codebook时间引起的model.sha256不同，语义内容相同。原生12/12一致且未修改，详见 `artifacts/fault_K44C002004_native_d_retest_20261129/`。
  **L1c同名实/虚线确定性转换（2026-11-30用户三点组合实证）**：普通线形硬闸不变；仅当完整GZEAB相同、GZECD/GZECE/GZELD/GZEEE/GZAG/GZEEC/GZEKG/KCDDEF/width/color一致、纯实线1与纯虚线2且有效aux=0、唯一端点≤1m、局部走向差≤15°时，建立独立L1c链接。多部件、重复端点、异名、属性冲突和端点竞争均fail closed；`certainty_transition`消融独立关闭。GZEEB及沿程单元不做等值闸，因为可记录确定性/沿程变化本身。
  **带外b长臂二次判别（2026-11-30）**：仅普通4000m规则完全无伙伴时启用；同实体双a带内未占用、上下弧侧最近且唯一、双a同侧、b严格居中、图面/弧臂均≤自适应上限、非退化且三点方向强支持；新组 `second_pass_long_arm`、weak=1，不替换既有a-b。`b_long_arm`独立消融，`outband`亦覆盖。
  K44用户目标000305+000304+000303转化为a302/a303-b304，F19/F011、a-b-a逆产状、seg140/141/143、方向通过。55→56组，原生a=103组合+12普通未组合+2非法；GZEEB=69/165，仅seg143语义未决→逆，seg140/141仅增aux且仍推测，其余19条仅实体引用/哈希更新。双开关消融逐字节恢复DecisionStore/55组/aux/实体/链接/走滑/GML，回归506 passed/1 skipped。
  J43/F50全管线186→183实体、59组不变，26条仅引用/哈希变化；三幅干净图幅同输入 `b_long_arm` 消融59/24/0且triplets/aux逐字节一致。该结果不是全舰队或独立地质泛化。最终根 `_k44c002004_b305_certainty_transition_20261130`，详见 `artifacts/fault_K44C002004_B305_certainty_transition_20261130/`。
  **GZELD=109不得作为矛盾理由（2026-11-30用户定版）**：`gzeld_semantic_for_review` 对109禁止把码级统计推导当作独立反证；显式图幅注册或用户码义裁定仍可生效，其他码优先级不变。统计提案表保留完整分布供裁定，但不生产段级矛盾。冲突横幅不再统一套aux产状模板，必须引用实际 `issue/evidence`。
  K44seg43/49/63/64/123的5条109推导横幅撤销，A23待裁9→4；其余seg89/175/187/239保留并展示真实证据。2586条DecisionRecord与SHA=f146fe…f21完全不变，56组/aux/实体/走滑不变，GZEEB=69/165；严格二遍31/0/0，回归509 passed/1 skipped，原生12/12不变。减少待裁不是精度提升。最终根 `_k44c002004_gzeld109_neutral_20261130`，详见 `artifacts/fault_K44C002004_GZELD109_neutral_20261130/`。
  **韧性t-b-t组合（2026-11-30用户定版）**：t是用户裁定合格三线组，两个t在同一实体成对；若唯一未占用b严格位于两个t之间、双t同侧而b异侧、图面/链弧臂长合格且b方向强支持，则形成t-b-t，独立 `deformationStyle=ductile`。不得把t当a、增加a/b票、自动判正逆或覆盖movementSense；缺倾角留空。注册表 `data/ductile_pairs_<key>.json` 只保存裁定t对，`calibrate/tbt.py` 重算当前实体的弧位/侧别/臂长/占用，失败拒绝；缺注册表清除陈旧输出。
  K44形成6个t-b-t：F015/204、F032/174、F033/99+108、F042/114、F043/130、F057/64。DecisionStore仅这7段增加证据引用和哈希，语义/状态/票仓不变；GML增加ductile说明，Lite增加deformationStyle和tbt_ids。既有56组、69/165、A23=4均不变；严格二遍31/0/0，回归515 passed/1 skipped，原生12/12不变。首轮字符串1894误与整数比较导致0组，未验收；字符串安全过滤和回归测试后重建。最终根 `_k44c002004_ductile_tbt_v2_20261130`，详见 `artifacts/fault_K44C002004_ductile_tbt_20261130/`。
  **t对自动指纹（2026-11-30定版）**：`calibrate/tfp.py`＋包数据 `t_fingerprint.json` 将t组抽象为三线、原生线型、双顶点、长度比、平行差、组内间距、宿主距离/夹角分布；t对要求成员不重叠、同实体、两组长度比和宿主夹角差合格。先在空间连通簇内枚举，再按宿主夹角离散度→平行差→长度比→宿主夹角差→组内距离评分；每宿主只接受唯一最优，最优并列unknown。45°为分布中心，不设±10°硬阈；人工注册表优先，自动来源=fingerprint_self_support，可用 `ductile_registry` 消融。
  自动恢复既有6对并提出F072/AFP02，用户图面接受为第7组（ADP07：000019/20/21＋000007/8/9＋b000037，seg72）。注册表最终7组与自动7组成员完全一致，8段仅证据引用/哈希变化，语义/状态/票仓不变；GML/Lite独立ductile，既有56组和A23=4不变。最终严格二遍31/0/0，回归518 passed/1 skipped，原生12/12不变。最终根 `_k44c002004_ductile_tbt_final_20261130`，详见 `artifacts/fault_K44C002004_ductile_tbt_final_20261130/`；仍不得冒充独立未见图幅泛化。
- **I44原生辅助点类别与注记（2026-11-25用户确认）**：I44C001001 的断层 a/b 原生点位于
  `LDZOFBB099.WT` 的 `CHFCEC=花纹`，不是默认“断层辅助点”；50/60/70倾角数字位于“说明注释”，
  仅在其与辅助符号同色同层且配对距离≤500m时进入本幅扩展池。配置由图幅级
  `fault_aux_profile_I44C001001.json` 提供并进入epoch，不得把“花纹/说明注释”全局解释为断层要素。
  原生 `GZECE=5/6/7` 不改写，图上50/60/70测量注记独立配对并存；旧空aux表不得作为“无产状点”的证据。
- **单实线侧单元规则（2026-11-21 用户裁定；2026-11-26时序补全）**：任一侧为松散第四系→第四系界线；
  岩浆岩与地层共存时先比较时代：晚期地层覆盖早期侵入岩→角度不整合，岩浆岩晚于被侵入地层→侵入接触，
  否则两侧均为地层→整合接触；同代或时代不明→分歧未裁定，空侧/未知类别不得冒用。
  第四系优先于岩浆岩混合宿主，断层/冰雪及专用线形仍居上游。该规则只决定接触类型，
  单元对唯一年轻侧或年龄秩继续独立补方向，禁止提前continue丢失A25 young_side。
  原生码义与自支持结果相异时保留反证和review，不静默改码；显式人工裁定才冻结终态。
  M45C004002 CHFCAC=000802 的晚期独山子组(1202)覆盖早期斜长花岗岩(602)，已由用户裁定为角度不整合。
- **A25精确关系裁定（2026-11-21）**：用户接受9组新增关系，正式画像=旧160+accepted9。
  `data/a25_relation_adjudications_<key>.json`绑定旧关系ID集合SHA-256与accepted/rejected精确ID；
  A25不得只按数量验收，旧集合替换、accepted缺失或rejected在场均不得PASS。裁定册进入epoch，
  不得通过修改EXPECT计数或删除新关系制造全绿。
- **WT 原生注记文本池（2026-12-02 用户图面核实65°）**：MapGIS 属性 `CHFCED` 可能只是类别，
  不是图面正文。`mapgis2shp.Reader` 按93字节记录 `@1–2` 文本字节长度和 `@3–4` section-1
  文本池偏移恢复 `annotation_text`，原生属性不改；越界索引必须失败。若属性表已有同名列，
  保留属性并把文本池值命名为 `annotation_text_pool`，不得丢字段或制造重复列。`auxchain/auxdisc`
  依次消费 `annotation_text_pool`→`annotation_text`→`CHFCED`，仅旧文件回退。K45 CHFCAC=000268
  的偏移741、长度2直接恢复65°，与b266组成 a278+a279-b266，最终13.1°∠65°；其余原生倾角
  同样按既有1:1距离配对恢复。DecisionRecord、断层性质与Codebook不得因补回观测值而重写。
  Writer 文本池写回仍属独立限制，不得宣称本次读取修复已覆盖所有写回场景。
- **断层／普通产状注记类别闭合（2026-12-06用户定版）**：普通地层产状注记不得与断层倾角注记混淆竞争。
  只有断层类、辅助点类或图幅显式配置的注记可进入断层倾角配对；废止普通`产状注释`的空间回退／局部恢复，
  不得以最近b、双向唯一、普通产状距离或同值关系跨类赋值或制造反证。人工注记归属另存
  `data/fault_dip_annotation_adjudications_<key>.json`，绑定原生注记与普通产状CHFCAC、源ID、原文和数值；
  `_fault_dip_annotation_class_audit_<key>.csv`记录每个合法数字的类别资格、人工宿主及排除原因，二者进入epoch。
  K45C002004专家裁定001612→000413／75°、001528→000294／50°、001556→000342／70°、
  001557→000341／60°，3组归属复核全部关闭；旧8条普通类断层倾角恢复全部撤销，最终仅断层类4对、
  106个仍unknown。DecisionRecord数组、codebook逐要素产品、251条movementSense不变，仅7个断层产品的
  `description`同步删除被撤销倾角。这是语义边界修复，不是覆盖率或准确率提升。
- **辅助点旋转与断层证据原子（2026-11-24）**：a/b 变体均须应用本幅注册或几何挣得的旋转约定；不得只给箭头应用而让 1519 等双短线退回 N-CCW。显式约定优先，缺省依次用 glyph rotations 的 conv/base、主 b 的 profile offset，最后才是 N-CCW；1851 基准南不得被默认基准北覆盖。所有晚期组合出站前重跑同一方向闸。`code_signature_hit / cover_evidence_kind / cover_edge_distance_m / cover_shared_boundary_m / cover_contact_type` 必须冻结：码级推测签名保留产品效力但排除独立 MLE；near_edge 仅 1 票弱佐证，不能独立形成推测断层，且零长度 Point/MultiPoint 接触不构成沿覆盖边缘，不得投票。
- **点级其他地质角色（2026-11-24 用户定版）**：原生 1281 也可能实际平行断层并表达其他地质含义，不得仅因字形为双短线就强制解释为断层上盘运动方向。此类裁定用 `fault_aux_point_overrides_<key>.json` 的逐点 `role=other_geologic` 退出全部断层辅助点语义池，绝不能扩展为整码排除；具体类型未明时保留 unknown。`adjudicated_non_attitude` 不等于 confirmed 编图错误，原生 WT/角度不改，点级裁定与排除清单进入 epoch。
- **点级非法a与距离带隔离（2026-11-29用户裁定）**：K44C002004 P20/P21=`a312/a313`（CHFCAC=000313/000314）以逐点 `role=exclude`、`class=invalid_fault_attitude_marker` 出池；不得扩展为1281整码排除，也不臆测具体编图错误。
  点级语义排除必须先保留原生点完成距离带参考群体计量，再在孤儿/归属/组合阶段前出池，防止全幅中位数变化冲掉其他既有组合；最终P20/P21原生不变，基线55组与DecisionStore逐条不变。
- **码级多义报告（2026-11-24）**：唯一最高票不足半数时保留完整分布和段级产品，但 `mle_mixed=True`、`source=MLE多义`、`semantic=""`，不得把不足半数的最高票写成具体码义或强证；最高票并列仍 `MLE未决`。独立样本不足 10 段只能标薄证，即使分布为 100%。near_edge 仅 1 票弱佐证，不得独立形成推测断层；Point/MultiPoint 零票。
- **断层段级MLE与两级产品兜底（2026-11-21定版；2026-12-07码级兜底定版）**：先由视觉与自支持形成逐段DecisionRecord，
  再按native GZEEB对有明确具体类型证据的段做经验MLE；unknown段不参与 `N(k,z)`、segs或分母，
  `断层泛称`即使被写成非空semantic也不是具体类型证据，统一排除出GZEEB MLE。
  无段级具体证据的转换产品依次采用：**唯一且可接受的码级语义→断层泛称**。码级兜底只接受非多义、
  非并列、`segs>0`的`MLE精化`语义或明确人工码级父类裁定；MLE未决／多义／并列不得选择具体类型。
  兜底仅写codebook逐要素`decision_products`，原DecisionRecord保持空语义／unresolved，兜底结果不得重新进入MLE。
  推覆／复活／活动等段级专属线形硬闸只约束本段直接resolved及MLE入样，不否决后续codebook产品继承；
  未决单实线段可继承唯一码级推覆语义，`nappe_linetype_required`和原生线形继续留账，产品标`code_fallback`，
  不得把该继承称作本段直接证据已决。
  码级条目保存`fallback_kind=code_level/generic_fault`、`code_fallback_segments/generic_fallback_segments`和
  `fallback_mle_eligible=False`；逐要素产品保存`specific_semantic/code_fallback/code_fallback_semantic/
  generic_fallback/fallback_source`，`semantic_from_decision()`核验原生码、DecisionRecord哈希和兜底资格。
  混合code仍只由具体类型拟合，未决段可继承该唯一码级语义但不反向改变码级分布；纯泛称code保持
  `semantic=""`、`source=MLE未决`，只允许泛称兜底。注册表/早先user仍仅validation，不得借兜底改写段级决定。
  线宽级别、属性级别和level_relation独立入DecisionRecord/Lite；级别张力不淆入性质样本。

## 包边界（2026-11-22 用户定版）

- mapgis2shp只负责原生矢量读取/转换、图形库解析及基于原生图形的忠实渲染。
- geosciml4china负责地质语义解析、GeoSciML转换和基于GeoSciML的语义渲染。
- 地质剖面、物化、置信、辅助点地质逻辑与语义渲染已内化到 `geosciml4china.semantics` 和
  `geosciml4china.render`；正式源码禁止重新导入 `pymapgis.semantics/rendering`。
- 公共原生接口可兼容2.7.1与2.7.3；旧根目录审计驱动的别名shim不属于生产包边界。
- `desktop/` 是可选 PySide6 + 本地 MapLibre 桌面薄层，唯一权威编辑源为独立 MapGIS 工作副本；
  原始导入源只读，JS 不得实现地质语义或直接写盘。首版编辑保持要素数量与行序，禁止新增/删除/
  重排越过 `_src_id` sidecar 约束；任何几何、属性或图形参数修改都令旧 L1/DecisionRecord/GML/
  Lite/epoch 对当前 revision 过期，必须在隔离子进程重跑 `prepare → convert`。地图显示使用独立
  WGS84 副本，禁止把 L0 的 CRS 标签覆盖当成坐标转换；正式 GeoPDF 仍走既有 render 链路。
- `desktop/native_style.py` 只消费 pymapgis 公开五库解码 API，禁止导入 `pymapgis.graphic` 私域。
  SLIB 与原生文件均只读，工程保存库哈希和独立 styleRevision；复杂线型/文本及屏幕花纹近似必须
  显式降级计数，不得把 MapLibre 预览称为 MapGIS 像素级或正式比例尺验收。

## 环境

- Python：`C:\ProgramData\anaconda3\python.exe`（PATH 上的 python 是 Store 占位 stub）。
- 依赖：`mapgis2shp>=2.2.1`（import 名 pymapgis；本地 editable：pip install -e /d/JWD）。
- Windows 控制台 GBK：用户可见输出避免 ✓/✗ 等字形（或 PYTHONIOENCODING=utf-8）。
