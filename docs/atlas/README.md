# GeoSema Atlas resources

本目录提供可直接打开的、自包含规范视觉语义资源，不依赖生产转换管线。

## 岩性名称与符号映射

[打开岩性名称与符号映射](lithology-symbol-mapping/index.html) · [页面预览](lithology-symbol-mapping/preview.png) · [验收](lithology-symbol-mapping/validation.json)

- 74条名称—符号映射，分为沉积岩、深成侵入岩、浅成侵入岩、喷出岩和脉岩；
- 6组跨类别重复符号，共14条记录；
- 保留希腊字母、拉丁字母及大小写；
- 附原页PNG、文字层、JSON和CSV；
- 资料标注“据 GB 958—89”，但未独立核验标准原文，不晋级生产codebook。

## 用户裁定语义SVG

[打开用户裁定语义SVG](user-ruled-semantic-svg/index.html) · [页面预览](user-ruled-semantic-svg/preview.png) · [验收](user-ruled-semantic-svg/validation.json)

- 25项已确认映射与1项待确认候选分开展示；
- 26个SVG独立保留，不覆盖其他Atlas代表；
- 定制SVG不声称与SLIB编号等价；
- 不修改生产codebook或DecisionRecord。

## 数据边界

`resource_manifest.json` 保存本目录全部文件的SHA-256。提交不包含原PDF、压缩归档、本地绝对路径、原生MapGIS图幅或私有工作区。所有页面均可离线阅读；可选外部字体不是SVG显示的必要条件。
