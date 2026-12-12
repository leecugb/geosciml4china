# 双短线变体的 SLIB 几何旋转基准

## 问题

断层上盘运动方向双短线不能共用一个隐含的北向旋转基准。原生 MapGIS 渲染器直接对 SLIB 初始几何应用原生 `angle` 的二维旋转矩阵；语义证据计算必须使用同一个初始轴线。

竖直初始变体与水平初始变体相差 90°。若对水平变体使用 `dip_az=(360°-angle)` 的北向公式，可能把真实的高角度关系误报为 `near_parallel_conflict`。

## 通用规则

`glyphcls.parallel_tick_base_azimuth()` 从实际解码的两条平行线计算初始方位角：

- 竖直双短线，例如 1281，基准为 `0°`；
- 水平双短线，例如 1519，基准为 `90°`。

`auxchain.apply_slib_tick_rotation_bases()` 只在没有更高优先级约定时补充该基准：

1. 图幅显式注册 `rotation_convention`；
2. 几何一致性扫描挣得的约定；
3. `glyph_semantics_<sheet>.json` 中的旋转注册；
4. 实际 SLIB 几何初始轴；
5. 既有 N-CCW 缺省回退。

因此，显式人工约定不会被几何默认覆盖。无法解码或形态不是平行双短线时，不创造新的几何约定。

对于水平初始轴、逆时针原生角 `φ`，北起顺时针方位角为：

\[
A=(90°-\phi)\bmod360°
\]

竖直初始轴继续使用：

\[
A=(360°-\phi)\bmod360°
\]

`dip_az` 仍按已注册的 `CCW/CW` 与基准角计算。该规则不依赖符号码特判，1519 只是水平变体的一个实证。

## 审计字段

`fault_aux_<sheet>.csv` 现在保存：

- `rotation_convention`：`CCW` 或 `CW`；
- `rotation_base`：实际使用的基准方位角；
- `rotation_source`：`registered`、`earned`、`glyph_registry`、`slib_geometry` 或 `default_N_CCW`。

这些字段用于复核方向证据来源，不改变原生 `angle` 或原生图形参数。

## 从双短线推广到平行直线笔划

`parallel_stroke_base_azimuth()` 将同一原则推广到两条或更多平行直线。三条竖线也可以确定 SLIB 初始轴，但不会因此被自动赋予双短线、韧性或其他地质角色。

`apply_slib_tick_rotation_bases(..., all_glyphs=...)` 对全部辅助子图执行几何方向记账：

- `parallel_strokes`：所有笔划为直线且方位一致，可确定初始轴；
- `non_parallel_or_curved`：非平行、折线、闭合或混合形状，方向保持未决；
- `decode_failed`：子图无法解码，不创造新约定；
- `convention_override`：显式注册、挣得或 glyph 注册约定优先。

非双短线的复杂符号只在几何方向明确时补充旋转基准，其语义池资格不变。新增 `slib_axis_status` 和 `slib_initial_azimuths` 字段，分别记录几何可解析状态和实际初始轴，防止把“方向可计算”误读为“地质角色已确认”。

## 图幅级人工角色裁定与几何默认分离

K44C001003 的后续用户裁定指出，1289 在本图幅代表逆冲推覆断层上盘运动方向（a），与断层倾向箭头 b 组成 a-b-a，表征逆冲推覆断层产状。该裁定通过独立 `fault_aux_code_semantics_K44C001003.json` 注册为 `tick_variant / family=1281 / N-CCW`，仅用于新的后评价隔离根，不能推广为其他图幅的 1289 全局含义。

该角色准入与几何解析分账：1289 的三条竖线仍保留其原始形状，N-CCW 基准为 0°，旋转来源为 `registered`。a-b-a 可提供逆冲／逆断层产状证据，但“推覆体边界”产品仍须满足原生三角齿线形硬门槛，不能仅凭组合绕过。

## K44C001003 修复证据

在零注入、无旧裁定的隔离根中，31 个原生 1519 点原先全部因为北向默认而被标为 `near_parallel_conflict`。改为 SLIB 水平初始轴后：

- 23 个 `perpendicular`；
- 8 个 `high_angle`；
- 0 个 `near_parallel_conflict`；
- 角度范围为 79.593°–89.579°；
- 有效产状组合由 6 组增至 24 组；
- GZEEB 直接产品由 11 增至 25，码本继承由 74 降为 60，泛称保持 5；
- GZBD 和 GZBBGA 的 DecisionRecord 哈希均零变化；
- 非 1519 点的角度状态不变；
- GZEEB 有 15 条记录哈希变化，其中 14 条语义或状态变化；
- A29 转为 PASS，双根重放为 PASS 31 / WARN 1 / FAIL 0；
- 初次修复回归为 743 passed / 1 skipped；平行笔划泛化后的完整回归为 746 passed / 1 skipped。

验收文件：`artifacts/K44C001003_horizontal_tick_rotation_20261208/rotation_fix_acceptance.json`。

此次修复由 K44C001003 的评价过程发现，因此该图幅已成为此规则的开发图幅。工程重放证明规则实现和可复现性，不构成独立未见图幅准确率；后续仍需另图幅冻结复验。
