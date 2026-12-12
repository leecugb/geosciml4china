# geosciml4china 公共原生—地质语义边界优化报告（2026-11-22）

## 优化目标

落实分工：mapgis2shp负责原生矢量读取/转换、图形库解析和原生图形渲染；geosciml4china负责
地质语义解析、GeoSciML转换和基于GeoSciML的语义渲染。

## 实际重构

- 将地质剖面、L0/L1物化、置信模型、辅助点地质逻辑和语义渲染实现内化到本包；
- 新命名空间：`geosciml4china.semantics` 与整合后的 `geosciml4china.render`；
- 所有生产导入由 `pymapgis.semantics/rendering` 改为本包实现；
- 保留mapgis2shp的Reader/Writer、Subgraph/LINESTY/Fillgrph/Colorlib/Pcolor及公共原生图形接口；
- 合并渲染 `__init__` 公共出口，没有保留两个平行渲染包；
- DZ/T共享花纹读取本包包数据，旧剖面脚本移除开发机绝对路径；
- 根目录旧审计驱动不修改，新增仅限旧驱动的隔离别名shim，不属于生产包边界。

## 测试优化

新增公共边界测试验证：

1. mapgis2shp公共原生功能入口；
2. 真实SLIB→geosciml4china断层语义→GeoSciML CGI词表；
3. 显式屏蔽旧命名空间时，语义核心仍独立可导入。

新增静态红线：

- 正式源码不得重新导入 `pymapgis.semantics/rendering`；
- 不得包含开发机绝对路径。

## 验证结果

| 环境 | 结果 |
|---|---|
| 边界重构＋mapgis2shp 2.7.3 | **305 passed / 2 skipped / 0 failed** |
| 同一代码＋mapgis2shp 2.7.1 | **305 passed / 2 skipped / 0 failed** |
| 2.7.3最终JWD生产核验 | **32 PASS / 0 WARN / 0 FAIL** |

最终生产根：`jwd_g4c_boundary_final_2_7_3_20261122`。

与重构前干净产品比较：2837条DecisionRecord逐字段完全相同，决策库内容SHA-256保持
`ad395131a4fd5efe777322ffb47ac7a82960b0f6d4419e072472a32984d231ec`。

最终epoch：`002b9c790424e1d3b501f94f9dd30aec35a59c55c13c1c70a5207bec4e50e95e`；
`canonical_semantics_accepted=true`；转换没有重标定。

## 边界结果

此前21项失败所依赖的外部旧模块已不再被生产包需要；不是通过删除、跳过或修改测试实现，
而是通过将属于geosciml4china的实现归还本包。公共2.7.3原生源码现在可以承担完整JWD语义生产链。

## 当前变更状态

这是当前本地分支的边界重构，尚未提交或推送。`D:\mapgis2shp`、外层mapgis2shp工作树、旧生产产品和正式GeoPDF均未修改。
CHANGELOG标为Unreleased，VERIFICATION和源文件MANIFEST已更新到最终验证结果。
