# 知序图书馆

## v2.2 · 统一 AI 助手

Windows 下解压后双击 `run-library.cmd`。首次启动会安装 Python 依赖。出现 Uvicorn 启动日志后访问 **http://127.0.0.1:8001/**，使用演示账号登录，打开侧栏的「AI 助手」。

如果首次安装时 PyPI 连接超时，可在项目目录运行 `./.venv/Scripts/python.exe -m pip install -r backend/requirements.txt -i https://pypi.tuna.tsinghua.edu.cn/simple`，完成后重新启动。

| 功能 | 演示流程 |
| --- | --- |
| 馆藏查询 | 填入示例或输入实际书名，查询当前库存和预约可借情况。点击确认借阅或预约，继续使用原站规则。 |
| 文献问答 | 导入文本 PDF、TXT 或 Markdown，或载入样例。检索后展开来源核对段落和页码。 |
| 数据分析 | 载入样例或粘贴 CSV 与笔记，执行分析，查看工具结果并导出 Markdown。 |

无密钥时可体验本地查书、文献检索和规则统计。有 DeepSeek 密钥时，在 PowerShell 中设置环境变量，并从同一个窗口启动。

```powershell
$key = Read-Host "DeepSeek API Key" -AsSecureString
$env:DEEPSEEK_API_KEY = [System.Net.NetworkCredential]::new("", $key).Password
.\run-library.cmd
```

已有的 `LLM_BASE_URL`、`LLM_MODEL` 和 `LLM_API_KEY` 同时配置时优先使用该兼容服务；馆藏和分析的模型工具调用要求服务支持 Chat Completions Function Calling。模型异常时仍可使用本地结果。

馆藏查询使用现有 SQLite 书目、借阅和预约表。文献按登录账号隔离，文献文本与索引保存在同一个数据库，账号删除时级联移除；模型生成时，命中的文献片段和分析所需的工具结果会发往配置的模型服务。分析任务的 CSV 和笔记在请求内处理。要沿用旧库，先停止旧服务并备份，再在启动前用 `LIBRARY_DB` 指向原数据库的副本。

## 基础项目

将原 C++ 控制台项目重构为面向 AI 应用开发学习的 Web 项目。

## 技术栈
- Python 3.12+、FastAPI、Pydantic：接口、类型校验、OpenAPI 文档。
- React 19、TypeScript、Vite：组件化、严格类型检查。
- SQLite：事务、库存一致性、数据持久化，适合课程及本地演示。
- 检索增强生成：馆藏关键词检索 + 可配置的兼容 Chat Completions 模型接口。

## 运行
先安装 Python 3.12+ 和 Node.js 22+。

在项目根目录执行：
```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend/requirements.txt
cd frontend
npm ci
npm run build
cd ..
.\.venv\Scripts\python.exe -m uvicorn main:app --app-dir backend --host 127.0.0.1 --port 8000
```
打开 http://127.0.0.1:8000 ，接口文档 http://127.0.0.1:8000/docs 。
已附带前端 dist 构建产物；不修改前端时可跳过 npm 命令。

开发时后端仍使用以上命令，前端另开终端执行 `cd frontend`、`npm run dev`，访问 Vite 输出的地址。开发服务器将 /api 转发到 8000。

## 演示账号
管理员：admin / Admin123!
读者：reader / Reader123!
首次启动可通过环境变量 ADMIN_PASSWORD 设置初始管理员密码；数据库生成后修改该变量不会重置密码。

## 保留的原功能
注册、登录、注销账号；图书新增、修改、删除、查询；读者新增、修改、删除、查询；借阅、归还、个人及全馆借阅记录；热门借阅及最新出版前十。
新增库存限制、逾期提示、续借一次、分页、响应式布局、密码哈希及后端角色权限。
导入原 books.txt 的全部图书；没有迁移原明文账号和历史借阅数据，以免错误关联，原压缩包保持不变。
有借阅历史的图书不可删除，以保留记录；归还后才能删除读者账号，删除账号同时移除其历史。

## v2.1 推荐接口
默认无密钥也能运行本地检索。启用模型前，在启动后端的终端配置：
```powershell
$env:LLM_BASE_URL='https://你的兼容服务/v1'
$env:LLM_MODEL='你的模型名称'
$env:LLM_API_KEY='你的密钥'
```
密钥仅保存在后端环境变量，不发送到浏览器。不自动配置收费服务。
阅读推荐会把问题和最多六条馆藏候选信息发送到你配置的模型，不发送读者姓名和借阅记录。
当前检索基线为书名、作者、出版社关键词匹配，尚未接入嵌入模型或向量数据库。若问句不含匹配关键词，会按未读及热门程度排序；模型输出未做严格引用校验，仍需核对下方馆藏。

## 测试
```powershell
.\.venv\Scripts\python.exe -m pytest backend/test_api.py -q
cd frontend
npm run build
```
API 测试使用临时数据库，验证角色权限、库存、重复借阅、记录隔离、续借、归还、注销及参数校验。

## 目录与边界
backend/main.py：业务 API、鉴权、数据库及模型适配。
frontend/src/main.tsx：React 页面与类型定义。
backend/seed.json：原图书数据。
backend/library.db：首次启动生成，可通过 LIBRARY_DB 指定位置。
当前为单机课程演示版，登录会话保存在内存，重启后需要重新登录。上线多人服务前应增加限流、持久会话、数据库迁移、审计日志及 HTTPS，改用 PostgreSQL 并增加自动化端到端测试。

就业作品集可以围绕“Python AI 应用后端 / 全栈 AI 应用开发”讲述该项目；当前实现不涉及模型训练，不宜描述成算法训练项目。后续可扩展嵌入检索、向量召回及重排，并增加推荐质量评估集。

## 本次完善（v2.1）
参考 Koha 流通模块的预约、续借规则与馆员工作台分工：https://koha-community.org/manual/23.05/en/html/circulation.html 。实现与本项目规模匹配的简化流程，未复制第三方界面资源。

- 浅色工作台：馆藏统计、逾期待办、7 天内到期、可借预约、分类分布。
- 馆藏分类、位置、简介编目；图书详情；分类与可借筛选；卡片/表格切换。
- 私人收藏书单，按用户隔离。
- 预约、取消、队列位置与到书可借状态；库存按队列保留，借阅成功自动完成预约；其他读者有预约时禁止续借。
- 管理员可设置借阅天数、在借数量上限、续借次数；规则存入数据库。
- CSV 导出馆藏及借阅记录，仅管理员可用；处理表格公式注入前缀。
- 修改个人密码并使已有登录失效。

本地新版预览使用 8001 端口（8000 已有旧服务）。部署时可选择空闲端口。
预约暂不设置取书截止期限，也不自动发送邮件或短信；到书状态通过网页实时展示。分类和馆藏位置的初始值是演示编目，管理员应根据实际书架调整。当前以书目+册数管理库存，尚未实现每册条码、罚金、采购与多馆区调拨。

自动化测试与截图见 VALIDATION.md。既有 library.db 会自动新增扩展表，保留已有图书与记录；交付压缩包不含本机数据库或 node_modules。
