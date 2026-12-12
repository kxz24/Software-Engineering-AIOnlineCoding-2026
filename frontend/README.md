# 前端

AICoding 在线编程考试平台。学生端提供考试、自检、编程工作台、练习和成绩报告。管理端提供考试配置、题库、监考、讨论举报处理和账号管理。

## 本地运行

使用 Node.js 18 或更新版本。在 `frontend/` 下运行：

```bash
npm ci
npm run startwithoutbrowser
npm run build
npm test -- --watchAll=false
```

开发端口为 3001，`/api/v1` 通过开发服务器转发到 `127.0.0.1:8000`。后端启动方式见 [后端说明](../backend/README.md)。生产构建输出到 `build/`。安装依赖时，`postinstall` 脚本将 Monaco Editor 运行时复制到 `public/monaco-vs/`，浏览器从站点本地加载。

## 源码

| 位置 | 职责 |
| --- | --- |
| `src/App.tsx` | 页面路由、会话、按角色展示导航 |
| `src/pages/` | 登录、学生端、工作台、考试管理、题库与账号 |
| `src/workspace/` | 可调整面板、代码编辑器、终端、助教和题面 |
| `src/api/` | 后端请求与返回契约 |
| `src/styles/` | 页面与工作台样式 |

工作台可拖动分隔线调整文件区、题面、编辑器和助教宽度，以及底部终端和结果区高度。分隔线获得焦点后可用方向键调整尺寸。工具栏可切换面板或恢复布局。窄屏通过工具栏切换主要面板。
