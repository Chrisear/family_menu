# 家庭点菜本地实现计划

目标是在 Windows 本地用浏览器完成家庭点菜闭环，并模拟 iPad 横竖屏使用。

1. `tests/test_menu.py` 先覆盖北京时间跨周、重复点菜、完成制作与上传的行为，再实现 API。
2. `menu/app.py` 提供会话、菜谱、点菜、周末安排、相册和设置接口。`menu/store.py` 管理 SQLite、每周边界和采购汇总，`menu/recommend.py` 根据食材、口味和制作历史排序。
3. `menu/catalog.json` 放置初始菜谱和有明确出处的真实照片。`menu/discovery.py` 通过公共菜谱来源提供新菜搜索；网络不可用时返回说明，家庭菜谱保持可用。
4. `menu/web/` 实现手机和 iPad 界面。使用同源静态页面和 API 便于本地预览，目录仍可按原 NAS 双容器方案分发。
5. `tests/ipad.cjs` 使用 Playwright 模拟平板触控，检查竖屏与横屏、主要操作、布局溢出与图像加载。执行 `.venv/Scripts/python -m unittest discover -s tests -v` 和 `node tests/ipad.cjs`，记录实际验证结果。
6. `project.bat` 提供 Windows 启动入口，`README.md` 说明本地启动、测试及数据位置。
