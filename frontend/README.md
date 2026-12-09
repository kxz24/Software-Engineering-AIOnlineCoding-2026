# 前端（`frontend/`）

AI Coding 在线编程考试平台的前端，按 `docs/prototype/本地预览版/` 中的高保真原型实现。

## 技术栈

- TypeScript 3.9 + React 16（Create React App / react-scripts 3.4.3）
- react-router-dom 5 管理路由，`@reduxjs/toolkit` + react-redux 管理登录状态
- Monaco Editor 在线代码编辑（静态资源本地加载，不走 CDN）
- 样式为原型中提取的纯 CSS 设计系统（`src/styles/`），不引入组件库

## 启动

```bash
cd frontend
#建议使用conda
npm install
npm start          # http://localhost:3000，自动打开浏览器
npm run startwithoutbrowser   # http://localhost:3001，不自动打开
npm run build      # 生产构建，产物在 build/
npm test -- --watchAll=false  # 页面冒烟测试（src/pages.smoke.test.tsx）
```

开发服务器通过 `package.json` 里的 `proxy` 把 `/api/v1/*` 转发到 `http://127.0.0.1:8000`，
所以本地联调时先启动后端：

```bash
cd backend
python manage.py makemigrations user problem exam   # 迁移文件被 backend/.gitignore 忽略，需各自本地生成
python manage.py migrate
python manage.py runserver 127.0.0.1:8000
```

> Node.js 18+。脚本里已带 `--openssl-legacy-provider`，用于兼容较新的 Node 版本。

Monaco Editor 的运行时资源不进仓库：`npm install` 时 `postinstall` 钩子
（`scripts/copy-monaco.js`）会把 `node_modules/monaco-editor/min/vs` 复制到
`public/monaco-vs`（已加入 .gitignore），页面加载与生产构建都使用这份本地资源。

## 目录结构

```text
src/
├── api/           后端接口（client.ts：认证 / 账号 / 题库 / 考试；urls.ts：接口与路由常量；format.ts：时间格式化）
├── components/    公共组件（Brand、Icon、Toast、CodeEditor=Monaco 封装）
├── layouts/       两端外壳：StudentLayout（顶部导航）、TeacherLayout（侧边栏 + 顶栏）
├── mock/          演示数据（仅剩工作台终端；其余页面均为真实接口数据）
├── pages/         页面
│   ├── LoginPage.tsx
│   ├── RegisterPage.tsx
│   ├── student/   02 我的考试、03 考试须知、04 做题工作台、05 提交结果、06 成绩报告、
│   │               自由练习（练习列表 / 练习页）
│   └── teacher/   07 考试管理、08 创建考试、09 题目配置、10 监考中心（+ /manage/proctor 选考页）、题库管理、账号管理
├── styles/        prototype.css（设计系统）、workbench.css（工作台，作用域 .wb-root）、app.css（布局自适应）
├── roles.ts       角色定义与角色首页
└── store.ts       Redux store（token + user）
```

## 路由

| 原型页 | 路由 | 角色 |
| --- | --- | --- |
| 01 登录 | `/login` | — |
| （原型外补充）注册 | `/register` | — |
| 02 我的考试 | `/exams` | 学生 |
| 03 考试须知 | `/exams/:examId/precheck` | 学生 |
| 04 做题工作台 | `/exams/:examId/workbench` | 学生 |
| 05 提交结果 | `/exams/:examId/result` | 学生 |
| 06 成绩报告 | `/exams/:examId/report` | 学生 |
| 06 报告列表 | `/reports` | 学生 |
| 个人中心 | `/account` | 学生 / 教师 / 管理员 |
| 自由练习 | `/practice` | 学生 |
| 自由练习页 | `/practice/:problemId` | 学生 |
| 07 考试管理 | `/manage` | 教师 / 管理员 |
| 08 创建考试 | `/manage/new` | 教师 / 管理员 |
| 08 编辑考试 | `/manage/:examId/edit` | 教师 / 管理员 |
| 09 组卷 | `/manage/:examId/problems` | 教师 / 管理员 |
| 10 监考中心 | `/manage/proctor`（选考）→ `/manage/:examId/proctor` | 教师 / 管理员；含 AI 使用面板 |
| 题库管理 | `/manage/problems` | 教师 / 管理员；支持 CSV / JSON 批量导入用例 |
| 账号管理 | `/manage/accounts` | 管理员 |

登录成功后按账号在后台记录的角色跳转：学生进 `/exams`，教师与管理员进 `/manage`。
注册成功即视为登录，同样按角色跳转；注册页开放「学生 / 教师」两种角色，管理员由后台分配。
受保护路由按角色校验（`App.tsx` 的 `RequireRole`）：学生访问 `/manage/*` 会被送回
`/exams`，教师访问 `/manage/accounts` 会被送回 `/manage`。

## 做题工作台（04）

- 拖动分隔条调整工作区宽度、助教宽度、题目高度和工程文件树宽度；分隔条聚焦后可用方向键微调，
  Home / End 调到最小 / 最大比例，双击或 Enter 恢复该分隔条的默认比例。
- 顶部「窗口」栏可暂时隐藏和恢复工作区、题目、助教；隐藏时保留编辑内容、对话草稿和进行中的请求。
  「恢复默认布局」恢复这三个窗口及外层分隔比例；布局调整仅在本次页面停留期间保留。
- 数据来自 `/api/v1/my/exams/:id`：题面、样例测试与初始代码由后端下发
  （隐藏测试不会下发到浏览器），左侧文件树按题目切换当前作答文件
- 代码区为 Monaco Editor：Python / C / C++ / Java 等语言语法高亮，编辑器右上角
  可切换当前文件的高亮语言（默认按题目判题语言）
- 代码草稿按考试自动保存到浏览器 `localStorage`（约 0.8s 防抖），刷新页面不丢失
- 「提交答卷」按题校验提交次数（上限由考试配置），当前只收卷存档
  （`status=pending`），判定结果与运行测试随判题服务接入；提交成功后进入
  05 提交结果页
- 侧边栏「保存草稿」可立即写入本地草稿；终端「测试 / 输出 / 问题」页签可切换，
  「清屏」清空当前内容（测试页签为演示数据，输出 / 问题随判题容器接入）
- Coding Agent 面板已接入 `/api/v1/agent/`：按考试 ai_mode 显示「按需答疑 / 可改代码」，
  受限模式按提问范围回答，完整代码由后端审查与过滤，
  SSE 流式展示回复、工具调用与 token 用量；三级模式可查看 AI 修改的 diff 并撤销，
  修改后编辑器自动同步服务端工作区

## 演示模式

已删除（`src/demo.ts`）：所有页面均使用真实后端接口，本地体验请先启动后端并
用种子账号登录（见 `backend/README.md` 的 `init_db` 说明）。

## 与后端的关系

目前后端提供的接口：

| 接口 | 方法 | 说明 |
| --- | --- | --- |
| `/api/v1/register` | POST | 注册（用户名 / 密码 / 姓名 / 角色），成功即返回 JWT |
| `/api/v1/login` | PATCH | 登录，返回 JWT 与角色 |
| `/api/v1/logout` | PATCH | 登出（无状态，仅清本地令牌） |
| `/api/v1/user` | GET | 当前登录用户信息 |
| `/api/v1/profile` | GET / PATCH | 个人中心资料、使用概况与本人操作记录 / 修改资料 |
| `/api/v1/profile/password` | PATCH | 修改密码（校验原密码） |
| `/api/v1/users` | GET / POST | 账号列表（角色 / 关键字筛选）、创建账号，仅管理员 |
| `/api/v1/users/import` | POST | CSV 批量导入（每行「账号,姓名[,角色][,邮箱]」，初始密码为账号），仅管理员 |
| `/api/v1/users/:id` | GET / PATCH | 编辑账号（姓名 / 角色 / 邮箱 / 重置密码），仅管理员 |
| `/api/v1/audit` | GET | 审计日志（登录与账号 / 题库操作），仅管理员 |
| `/api/v1/problems` | GET / POST | 题库列表（关键字 / 题型 / 语言筛选）、创建题目，教师 / 管理员 |
| `/api/v1/problems/:id` | GET / PATCH / DELETE | 题目详情、编辑（含测试样例整体替换）、删除，教师 / 管理员 |
| `/api/v1/problems/samples/import` | POST | 批量导入 CSV / TSV / JSON 测试用例（默认隐藏），教师 / 管理员 |
| `/api/v1/exams` | GET / POST | 考试列表（`status` 筛选）、创建考试（草稿），教师 / 管理员 |
| `/api/v1/exams/:id` | GET / PATCH / DELETE | 考试详情、编辑（开始后冻结）、删除（仅草稿），教师 / 管理员 |
| `/api/v1/exams/:id/problems` | PUT | 组卷：整体替换题目与分值（顺序即题序），教师 / 管理员 |
| `/api/v1/exams/:id/candidates` | PUT | 考生名单（空数组 = 全体学生），教师 / 管理员 |
| `/api/v1/exams/:id/publish · withdraw · archive` | POST | 发布 / 撤回（开始前）/ 归档（结束后），教师 / 管理员 |
| `/api/v1/exams/:id/submissions` | GET | 本场考试提交记录（`problemId` 过滤），教师 / 管理员 |
| `/api/v1/my/exams` | GET | 我的考试列表，学生 |
| `/api/v1/my/exams/:id` | GET | 考试详情：题面 + 样例 + 初始代码（无隐藏测试），学生 |
| `/api/v1/my/exams/:id/problems/:pid/submissions` | GET / POST | 某题提交历史（含代码）/ 提交答卷（异步判题），学生 |
| `/api/v1/practice/problems` | GET | 开放自由练习的算法题列表，学生 |
| `/api/v1/practice/problems/:id` | GET | 练习题目详情（题面 / 公开样例 / 初始代码） |
| `/api/v1/practice/problems/:id/submissions` | GET / POST | 练习提交历史 / 提交判题 |
| `/api/v1/practice/submissions/:id` | GET | 单次练习判题结果 |
| `/api/v1/practice/problems/:id/comments` | GET / POST | 题目评论区（可附代码、可用 parentId 回复） |
| `/api/v1/practice/comments/:id` | DELETE | 删除自己的评论（教师 / 管理员可删任意；顶层删除会级联回复） |

令牌保存在 `localStorage`，请求时原样放在 `Authorization` 头里（不带 `Bearer` 前缀）。
除认证外的入口（账号、导入、审计、题库、考试）统一走 `client.ts` 的 `request()`，
非 2xx 抛 `ApiError`，页面 catch 后展示错误与重试。
仍使用演示数据的部分：工作台的终端页签（`src/mock/workbench.ts`）；Agent 会话、判题结果、自由练习与评论区均已接真实接口。

## 后续工作

- 找回密码、教师子角色（命题人 / 监考 / 面试官）权限细分尚未实现。
- 工作台的终端运行测试 / 输出仍是演示数据，等待沙箱运行能力接入。
- 成绩与判定结果展示（05 / 06 / 成绩分析）随判题服务接入（迭代计划第三、四轮）。
