# 家里吃什么

家庭点菜网页，默认使用江苏无锡的时令食材表。家人平时点想吃的菜，掌勺人在周末定餐次和份数。做完可以上传照片、记录心得并打分。

## 本地启动

Windows 先安装 Python 3.10，然后在项目目录运行 `project.bat`。第一次运行会创建虚拟环境、安装依赖，服务就绪后会打开 [家庭菜单](http://127.0.0.1:8081)。

首次启动时，掌勺人的默认口令为 `admin`。在另一个 PowerShell 窗口到项目目录运行 `.\project.bat access`，可查看当前的掌勺人和家人口令。家人登录时还需填写昵称。口令保存在 `.local/local-access.json` 的 `admin` 和 `family` 字段值里。重复运行启动脚本会提示家庭菜单已在运行。

家人本周重复点同一道菜只算一票。「本周想吃」和「周末安排」有历史记录时可切换周次。

端口可通过 `MENU_PORT` 设置。若要在同一局域网的实体 iPad 上打开，在 PowerShell 运行 `$env:MENU_HOST='0.0.0.0'; .\project.bat`，用 iPad Safari 访问这台电脑的局域网地址和对应端口。Windows 防火墙需允许所选端口在家庭网络内入站。

数据库、实做原图和网页用照片保存在 `.local/`。备份时先停止程序，再复制整个目录。恢复时将备份目录设为 `MENU_DATA_DIR`，用同一程序启动。实做支持 JPEG、PNG、WebP、HEIC，单张最多 20 MB。显示副本会移除定位等元数据。

## 菜谱和照片

家庭菜谱内置各地家常菜，来源包括 [HowToCook](https://github.com/Anduin2017/HowToCook)、[TheMealDB](https://www.themealdb.com/docs_api_guide.php)、[Wikibooks Cookbook](https://en.wikibooks.org/wiki/Cookbook:Table_of_Contents)、[Wikimedia Commons](https://commons.wikimedia.org/) 和各地菜馆的公开菜单。「找菜」和「今日推荐」展示有本地实拍或家里实做照片的菜。点进菜谱再点「查看大图」，可以看完整实拍和署名。原有点菜、计划和相册记录保留。

「找菜」支持水产、蔬菜、肉类、蛋类、豆制品、主食和汤羹。食材类别按主料判断，主食和汤羹也可以按成品菜式筛选。可同时用菜系、食材分类、关键词和耗时筛选。水产分类里的鱼、虾使用总项，想找鳊鱼、鲫鱼、河虾、基围虾或罗氏虾时，直接搜索名称即可。菜馆菜也可用店名搜索。Wikibooks 拓展菜谱的详细做法见原菜谱链接，掌勺人核对食材后可将其加入每日推荐。

应用内联网发现使用 TheMealDB，需要网络，支持常见中文关键词和英文。带有实拍的搜索结果可加入本周想吃，随后由掌勺人核对食材、做法、口味和菜系，使它进入每日推荐候选。

## NAS 上如何形成推荐

推荐由后端在家庭网络内计算。每天按北京时间首次打开「今日推荐」时生成四菜一汤并写入 SQLite，供家人共用。菜单搭配两道蔬菜、两道蛋白质菜和一道汤。蛋白质菜优先搭配肉或水产与蛋或豆制品。断网时也能计算并查看本地照片。

候选先排除含家庭忌口的菜、尚未核对的外部菜谱和最近七天实际做过的菜，并按北京时间周一至周日排除已推荐过的菜及同种主食材。换一批时也会保留此前展示记录，系统为本周剩余日期预留候选。做法优先轮换，排序继续参考无锡时令、近四周的点菜与评价和实做记录。遇到候选不足时，页面标出缺少的菜品类型。

「找菜」可以按湘菜、江西菜、山东菜、四川菜、广东菜、无锡菜、浙江菜、淮扬菜、东北菜、陕西菜、闽菜和新疆菜筛选，也支持以赣菜、鲁菜、浙菜、福建菜等名称搜索。每日推荐由全家共用。系统按成员汇总近四周每个菜系的选择与评分，再合并各成员的信号。一次点菜只会略微调整，多次选择或好评会逐步提高该菜系的排序。候选充足时，每批尽量涵盖至少三个菜系，同一菜系一般至多两道。

新部署从内置带图菜库开始，有家庭选择和实做记录后会用这些数据排序。联网发现只在用户搜索时调用菜谱来源。掌勺人核对新菜的食材、做法和口味后，推荐引擎才把它纳入候选。

使用 `.\project.bat nas` 可在 `exports/` 生成代码 ZIP 和校验清单。首次迁移可使用打包脚本同时暂存代码和单独的数据快照。例如在 Windows 运行 `.\.venv\Scripts\python.exe scripts\prepare_nas.py --stage G:/family-menu --from-data .local --bind 192.168.1.100`，将示例 IP 换成本机 NAS 的局域网地址。数据快照包含数据库、登录配置和已入库照片。内置菜谱图随网页发布，NAS 无需安装 Node.js。

已有部署可以切换到 [镜像版 Compose 配置](deploy/nas/compose.registry.yaml)，之后从 Docker Hub 拉取新版。GitHub Actions 负责构建、验证和发布镜像。具体步骤见 [NAS 部署说明](deploy/nas/部署说明.md)。

## 本地验证

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
npm ci
npx playwright install chromium webkit
npm run test:ipad
$env:MENU_TEST_WEBKIT='1'
npm run test:ipad
```

模拟测试使用 iPad Pro 11 横竖屏和触控事件，包含登录、找菜、点菜、周末安排、采购清单、实做照片和评价。测试创建独立数据目录，截图保存到 `.local/ipad-tests/`。通过 WebKit 模拟验证布局和交互，实体 iPad 系统相册选取与相机权限需在真机上验收。
