# 泛化原生解析：方向策略与类别普查

## 方向策略不是全局码表

`direction_policy()` 将走滑编码分为三类，并对非法组合失败关闭：

- `left_right_at_code_level`：图幅使用不同编码分别表示左行和右行，语义必须是左型或右型走滑断层；
- `none_at_code_level`：图幅仅使用走滑父类，必须同时声明 `segment_refinement_policy=preserve_directional_evidence`；
- `unspecified`：未声明方向策略，保持未决，不自动继承方向。

库尔干等左右行分码图幅使用 `directional`，K44C001003这类父类图幅使用 `parent_only`。两种模型不能互相套用。

`code_level_parent_only` 只允许父类产品继承，父类记录不进入MLE，段级左右行继续由合法钩证据细化。

## 原生类别普查

`probe()` 现在同时输出：

- `aux_filter_candidates`：全部WT类别、符号计数、1281伙伴、可选b码、资格和选择规则；
- `line_aux_category_census`：098的CHFCCD计数，不附语义。

`choose_aux_category()` 保留原来的首兼容类别默认选择，因此既有管线语义不因普查而自动改变。普查只是让新图幅的类别证据可见，避免只检查第一个类别或遗漏合法变体。

098的 `categories` / `category_aliases` 仍需显式声明，不能因为普查出现某个词就自动赋义。无效、空白或矛盾配置必须失败。
