# G4C Desktop：MapGIS 工作副本 → GeoSciML

## 用途与边界

G4C Desktop 是现有 `geosciml4china` 转换内核的桌面薄层：

- PySide6 提供原生窗口、图层树、属性面板、日志和文件对话框；
- Qt WebEngine + 本地 MapLibre GL JS 提供 Mapbox Style Spec 矢量预览；
- QWebChannel 只暴露白名单编辑命令；
- Python GeoDataFrame 持有权威原生 CRS 数据、事务、revision 和撤销/重做；
- 原始 MapGIS 目录只读，独立工程保存工作副本；
- `prepare → convert` 在独立子进程中运行，地质语义规则仍由现有包负责。

OSM/iD 仅作为选择、节点和属性编辑的交互参考；本应用不实现 OSM 图模型、账号、changeset 或在线提交。

## 安装与启动

在 `source/` 目录安装可选桌面依赖：

```bash
python -m pip install -e ".[desktop]"
g4c-desktop
```

也可直接运行：

```bash
python -m geosciml4china.desktop
```

打开已有工程：

```bash
g4c-desktop --project /path/to/project
# 显式绑定 / 重新绑定 SLIB；YMCK 只能在已有真值依据时选择
g4c-desktop --project /path/to/project --slib /path/to/SLIB --channel-order KCMY
```

运行时不需要 Node、npm、网络、CDN 或 Mapbox token。MapLibre 6.20.0 的 JS 模块、Worker、CSS 和 BSD-3-Clause 许可证随包分发，启动时按 `web/vendor/assets.json` 验证 SHA-256。

### 重建本地地图资源

仅修改前端资源时需要 Node/npm：

```bash
npm ci --prefix frontend --ignore-scripts
python -I tools/copy_maplibre_assets.py \
  frontend/node_modules/maplibre-gl \
  src/geosciml4china/desktop/web/vendor
```

`frontend/package-lock.json` 固定依赖。复制工具不执行第三方脚本，并验证包名和版本。

## 导入与工程

1. **文件 → 导入 MapGIS 目录**，或 **打开 MapGIS 文件（多选）** 直接选择同目录 WT/WL/WP。
2. 选择一个空目录作为工程；原始目录与工程目录不得相同或相互嵌套。
3. 输入图幅号。若它匹配现有图幅注册表，工程复用该图幅的语义配置。
4. 应用复制 WT/WL/WP、`data/` 及根级 JSON/CSV 映射和裁定侧车，并记录原始文件 SHA-256。
5. 自动发现源目录下的 `SLIB`/`slib`，或通过 **工具 → 绑定 / 更换 SLIB 目录** 显式选择；取消时使用明确标注的简化预览。

工程根沿用现有 sheet-root 契约：

```text
project/
  *.WT / *.WL / *.WP          权威工作副本
  data/                      独立映射与裁定侧车
  .g4c/project.json          revision、CRS、ID、源/工作文件哈希、SLIB 绑定与 styleRevision
  geojson/                   现有 prepare 生成的派生数据
  output/geosciml/           现有 convert 生成的 GML/Lite/验证产品
```

**打开工程**会检查各工作文件哈希。发现半完成保存事务时先恢复上一份完整 revision；发现外部修改时 fail closed，不继续猜测语义行号。

## SLIB 原生样式预览

`desktop/native_style.py` 只调用 pymapgis 的公开 `GraphicLibraries`、ColorLib/PcolorLib、SubgraphLib、LinestyLib 和 Fillgrph 解码 API，不导入私有 `pymapgis.graphic` 渲染函数。

- **WP**：Pcolor 优先、ColorLib 回退的原生填色；`class=0` 排除；支持的 Fillgrph 几何生成透明平铺 PNG。
- **WL**：原生颜色、宽度、实线和简单 inline dash；真正独立的辅助记录单独叠加，`aux_flag!=0` 时按原生规则归零，范围内变体不重复叠加。
- **WT**：Subgraph 线、弧、圆和已裁定填充生成未旋转透明 PNG；使用 `min(width,height)` 等比缩放，原生 CCW 角度映射为 MapLibre `icon-rotate=-angle`。透明边界围绕原生参考点对称扩展，避免锚点漂移。
- **明确降级**：文本注记、复线/偏移线、沿线点齿刺等不能直接由 dash 表达的结构。Fillgrph 的屏幕平铺、相位和物理尺寸也始终标为近似，并在 UI/报告中计数。

工程保存 SLIB 路径、各库字节数/SHA-256、颜色通道和独立 `styleRevision`。库丢失或内容变化时必须显式重新绑定，不自动接受新哈希。切换 SLIB 原子保存显示配置，但不修改原生数据 revision、编辑 dirty 或语义 built revision。

地图图片 ID 绑定库指纹和 PNG 哈希；前端异步加载全部图片并按 generation 防止旧 SLIB 结果覆盖新结果。加载失败的符号/花纹回到可见的简化样式并进入日志。

## 编辑

### 工具

- **V / 浏览选择**：单击要素，属性面板显示字段和值。
- **N / 编辑节点**：显示当前要素的节点和中点。
- 拖动点或节点：一次完整拖动对应一条撤销记录。
- 单击蓝色中点：在线段上插入节点。
- **Alt + 单击节点**：删除节点；线至少保留两点，面至少保留三个不同节点并保持闭合。
- **Esc**：取消拖动草稿或选择。
- **Ctrl+Z / Ctrl+Y**：撤销 / 重做。
- **Ctrl+S**：保存并逐层 Reader 回读校验。
- **F**：适应全部可见图层。

### 首版只读范围

- 新增、删除、重排、split/merge 和共享拓扑编辑；
- MultiPoint、MultiLineString、MultiPolygon、带洞面和无效几何；
- 含原生文本注记的 WT 整层，避免 Writer 丢失辅助注记段；
- 日期等未安全实现的原生字段类型；
- GeoSciML Lite 派生产品。

保持要素数量和行序是首版的硬约束：现有标定 CSV、图形 sidecar 和 DecisionRecord 使用 `_src_id` 行键。只有 UUID → 原生行 → DecisionRecord 的显式映射完成后，才应开放新增/删除。

### 原生字段限制

文本按 MapGIS GBK 和原始字段描述符的字节长度检查。超长或不可编码文本在提交时被拒绝，不允许保存截断值。图形参数也可能是地质语义证据，修改后同样令整幅派生产品过期。

## CRS 与地图预览

权威几何始终保持 Reader 的原生 CRS。MapLibre 使用独立的 EPSG:4326 显示副本：

```text
canonical native CRS → to_crs(4326) → MapLibre
MapLibre edit → validate WGS84 → inverse transform → canonical native CRS
```

未知 CRS、非法经纬度、非有限逆投影坐标均拒绝编辑。现有 L0 的 CRS 标签覆盖不等于坐标转换，因此桌面地图不直接把 L0 当通用 WGS84 输入。

地图 GeoJSON 只携带内部数值 ID、`G4C_ID`、可编辑状态及语义样式所需的白名单字段。完整原生属性由 Python 在选中要素后读取；这样可避免原生异常数值（例如超大 `长度` 占位值）触发矢量瓦片 64 位编码溢出，也减少地图传输量。

当前地图是**交互预览**：支持上述 SLIB 子集，但无在线底图或完整 MapGIS 像素级复刻；复杂地质符号、文本布局和严格比例尺正式产品仍以现有 Matplotlib/GeoPDF 流程为准。

## 保存与导出

保存时所有脏图层先写同目录临时 MapGIS 文件并回读，验证要素数、行序、G4C_ID、几何和字段值。`.g4c/save-transaction.json` 与备份用于崩溃恢复，工程清单最后切换，避免静默混合多个图层版本。

**导出 MapGIS**要求工程已保存并选择空目录。导出复制当前工作副本并附哈希清单；不会覆盖原始导入源。Reader 回读和哈希验证不等于真实 MapGIS 原生应用验收，导出清单明确记录 `native_application_acceptance=not_tested`。

## GeoSciML 转换

选择 **工具 → 重新构建 GeoSciML**。应用要求先保存，锁定编辑桥，然后运行：

```text
python -m geosciml4china.desktop.runner --project PROJECT --revision N
  → pipeline.prepare()
  → pipeline.convert()
```

子进程重新注册 Sheet，核对 revision 和原生文件哈希；失败不发布新产品。只有已注册 `semantics.profile.PROFILES` 的图幅可自动转换。其他 MapGIS 数据可导入、编辑和导出，但界面会明确说明缺少语义剖面。

任意几何、属性或图形参数修改都会令旧 L1、DecisionStore、GML/Lite、样式、验证和 epoch 对当前 revision 过期。必须重跑完整 `prepare → convert`，不能只沿用旧 DecisionRecord 跑 `convert`。

绿色运行报告属于 operational verification，不是独立金标准地质准确率证明。

## 开发结构

```text
desktop/project.py       工程、源哈希、事务恢复、Sheet 注册
desktop/document.py      原生 GDF、命令栈、revision、安全保存/导出
desktop/display.py       原生 CRS ↔ WGS84 显示快照、Lite CRS 绑定
desktop/style.py         Mapbox Style Spec v8 交互样式
desktop/native_style.py  公开 SLIB 解码 → DTO、Subgraph/Fillgrph PNG 与保真报告
desktop/bridge.py        QWebChannel 白名单协议
desktop/jobs.py          QProcess 适配
desktop/runner.py        隔离的 prepare → convert 子进程
desktop/mainwindow.py    Qt 原生窗口与面板
desktop/web/             本地 MapLibre 和节点手势
```

## 测试

```bash
python -m pytest -q tests/test_desktop_document.py tests/test_desktop_runtime.py
# 公共 SLIB 测试库可用时：
python -m pytest -q tests/test_desktop_native_style.py
node --test tests/desktop_js/editing.test.cjs
```

真实 WebEngine 冒烟（需已有公共或测试工程）：

```bash
python -m geosciml4china.desktop \
  --project /path/to/project \
  --slib /path/to/SLIB \
  --smoke-test --smoke-output /path/to/window.png
```

该入口等待 QWebChannel、真实地图快照和 canvas，再模拟单击一个可编辑点、检查属性面板并切换节点模式，最后保存窗口截图。单元测试通过不代表 WebGL、真实窗口、完整 GeoSciML 管线或 MapGIS 原生应用验收已通过；这些结果应分别记录。

若 Conda 的 `QtWebEngineProcess` 以 `0xC0000135` 崩溃，请使用独立 Python 3.12 虚拟环境安装标准 PyPI `PySide6` 桌面依赖，不要把远程 CDN 或禁用安全机制作为修复。
