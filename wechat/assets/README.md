# v2 Demo 装饰素材

PNG 是从 v2 Demo 的颜色、尺寸和渐变参数绘制的代码素材，不是新闻图片。对应 SVG 保留可编辑的斜纹/渐隐线来源。生成脚本保存在本机 `outputs/verification/2026-10-04/build-reference-assets.py`，仅构建时使用 Pillow；运行新闻系统不增加 Pillow 依赖。

- stripe-header / stripe-footer：蓝黑斜纹，显示高度 7px / 9px。
- mail-left / mail-right：摘要过渡的淡蓝/淡黑渐隐细线，显示高度 1px。
- news-left / news-right：新闻分隔的渐隐细线，显示高度 1px。
- mail-divider / news-divider：当前 v4 使用的整行渐隐背景线，100% × 1px；中心文字/双星以同色背景遮罩。
- envelope：24px 圆形渐变信封。
- footer-line：118px × 2px 蓝黑双色细线。

模板使用 `src="wechat-asset:assets/名称.png"` 或 style 中的 `background-image:url(wechat-asset:assets/名称.png)`，发布层只读取模板目录内 PNG/JPEG；文件 hash 参与草稿指纹。本地 preview 使用内嵌 data URL；推送前每种素材上传一次并替换为微信图床 URL。替换仅限 src/style 属性，不改正文文字。装饰上传失败会停止创建草稿，新闻图片上传行为维持现有独立流程。

当前 v4 只在新闻之间输出 news-divider，末条不输出：单条稿件使用 5 种装饰，多条使用 6 种。原 mail-left/right、news-left/right 保留作为历史颜色/渐变参照，当前模板不引用。斜纹图片附带 min/max-height（7px/9px），背景线为 100% 1px 居中/no-repeat，中心遮罩 128px/46px。微信回读曾删除 calc 宽度，当前模板不再使用 calc 或布局表格；背景 URL 与几何参数已通过回读，最终手机绘制仍待复核。

复制模板到其他配置工作区时，需同时复制 assets。已上传后的 `.wechat-safe.html` 使用微信图片 URL，可用于人工复核；只做本地 preview 的文件仍含内嵌素材，不代表可以直接粘贴到微信。
