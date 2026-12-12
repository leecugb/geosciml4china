# mapgis2shp × geosciml4china 集成测试边界审计（2026-11-22）

## 审计原则

按当前分工重新判定集成测试：

- mapgis2shp：原生矢量读取/转换、图形库解析、基于原生图形库的渲染；
- geosciml4china：地质语义解析、GeoSciML转换、基于GeoSciML语义的渲染。

公共集成测试应通过mapgis2shp公开原生API交接证据，不能要求geosciml4china语义核心反向依赖
`pymapgis.semantics`，也不能把 `pymapgis.rendering` 的可选内部实现误当成公共语义渲染接口。

## 发现的问题

### 1. 产状测试越过了语义边界

`test_attitudes_fit.py` 的3项测试直接monkeypatch `pymapgis.semantics.profile.read_profile`。
这实际测试的是旧工作树剖面依赖，而不是geosciml4china自身语义配置的独立性。

### 2. 渲染测试绑定可选内部模块

`test_certified_geopdf.py` 和 `test_render_frame.py` 直接消费：
`pymapgis.rendering.pdf_writer`、`pattern_engine`、`ir` 等内部实现。
其中连fail-closed CLI测试也会在导入阶段因模块不存在而失败，无法区分公共接口问题和内部模块缺席。

### 3. 旧包边界注释已经过时

`test_package_boundary.py` 把 `pymapgis.semantics/rendering` 称为“既定耦合点”。
在当前功能分工下，这些只能作为旧工作树兼容层，不能继续作为公共集成契约。

### 4. 实际源码仍有历史耦合

AST清单发现20个geosciml4china源码文件含上述旧命名空间导入。此项属于代码架构整改范围，
不能仅通过修改测试或跳过失败来掩盖。

## 新增的公共边界测试

新增 `tests/test_public_native_semantic_boundary.py`，三项测试：

1. mapgis2shp公共API完整暴露读取/转换、图形库和原生渲染入口；
2. 真实SLIB经公共 `GraphicSemanticResolver` 解析：
   - 2|0→推测断层→CGI fault；
   - 38|2→推覆体边界→thrust_fault；
   - 18|0→复活断层→fault；
   同时验证一级线宽和visual_form守卫；
3. 在显式禁止 `pymapgis.semantics/rendering` 导入的子进程中，
   geosciml4china的DecisionRecord、视觉语义和GeoSciML映射核心仍能独立导入。

这些测试不读取原始JWD测试数据，也不使用旧full-stack命名空间。

## 实测

| 测试 | 结果 |
|---|---|
| 新公共边界测试，mapgis2shp 2.7.3 | **3 passed** |
| 新公共边界测试，mapgis2shp 2.7.1 | **3 passed** |
| 新测试并入2.7.3核心套件 | **263 passed / 2 skipped** |

此前21项旧工作树耦合失败未删除、未改成跳过、未修改EXPECT。它们仍需按旧兼容层逐测试重写或迁移。
当前2.7.3精简副本不含完整semantics/rendering工作树，本轮没有启动JWD全生产兼容运行。

## 后续整改顺序

1. 将产状测试改为monkeypatch geosciml4china自身配置/剖面入口；
2. 把原生渲染公共API测试与可选 `pymapgis.rendering` 内部测试分离；
3. 将旧full-stack测试显式归入legacy integration，而不是混入公共核心套件；
4. 逐步消解源码中20个文件的历史耦合，再增加静态红线闸；
5. 完整2.7.3工作树可用后，再执行2837条DecisionRecord差分和32项GeoSciML生产核验。

## 当前变更边界

新增测试文件目前是本地未提交变更，未推送。未修改生产代码、原始数据、既有生产产品或远程分支。
