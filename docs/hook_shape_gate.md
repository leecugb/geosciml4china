# 走滑钩子图形态硬门槛

## 用户定版（2026-12-05）

把闭合三角形1397识别成走滑钩是错误的。判别走滑钩时，务必读取子图或线要素的真实几何，再加以判别。

## 点符号（Subgraph）

`calibrate.glyphcls.hook_shape_gate()` 是进入钩语义池前的强制闸：

- 每个成员都必须由Subgraph实际解码；
- 仅 `hook_component`、`hook_glyph` 合格；
- `closed_marker`、`complex`、`strike_dip`、`double_tick`、`single_stroke`、`empty` 均拒绝；
- 缺库、缺分类或解码失败同样拒绝，不得退化为纯空间配对；
- 注册钩族不绕过自动形态闸。特殊人工裁定必须另走可追溯的human_ruling。

1397是4顶点闭合三角形，不是开放钩。原生点仍保留，排除只作用于钩语义池。排除记录写入 `_fault_hooks_shape_excluded_<key>.csv` 并进入epoch。

## 线要素（098）

`LDZOFBB098.WL` 的钩由lineaux读取实际折线顶点、转折、主杆与宿主关系，不属于点符号分类器。点层与线层不得因符号码或空间接近而混用证据。

## 评价边界

形态闸只证明“什么可以进入钩候选池”，不直接证明左右行。删除错误钩票后，其他间接票仍需独立审查；工程PASS、冲突数减少和渲染通过均不等于独立地质准确率。
