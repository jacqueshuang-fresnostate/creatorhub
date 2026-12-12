# J-hub · 界面与交互规范

J-hub 基于 [CreatorHub](https://github.com/3441293738/creatorhub)。工作台以内容层级和操作效率为主，统一明暗主题、折叠导航、移动抽屉、数据卡片和账号门户。

## 1. 技术栈与文件边界（必须遵守）

J-hub 前端为 **零 CDN 原生模块化 CSS + Vanilla JS + React 19 + Radix UI + esbuild**：

- **可编辑源码**：
  - `app/web/appearance.css`：浅色/深色与 11 平台主题色 Semantic Tokens。
  - `app/web/studio.css`：最终的工作台布局、组件层级和自适应概览。
  - `saas/pages.py` 渲染会员门户。`saas/portal.css` 和 `portal.js` 管理公共页面、明暗主题与轮播，`forms.css` 和 `forms.js` 管理表单反馈，`console.css` 管理会员及运营后台。关闭 JS 后可使用原生表单。`app/web/member-session.js` 只由会员模式加载，用于防止切换身份后的旧页面误写。
  - `app/web/workbench.css`：工作台核心视觉、组件样式、动效曲线与各面板精修。
  - `frontend/styles/base.css`：基础壳层与矩阵模块基础样式（由 `build.mjs` 内联进 `app/web/index.html`）。
  - `frontend/agent.css` / `frontend/agent*.jsx`：全局 AI 助手浮窗样式与逻辑。
  - `frontend/ui/motion.js` / `frontend/ui/primitives.jsx`：Web Animations API 动效原语与 Radix UI 封装。
  - `frontend/matrix/*.jsx`、`frontend/html/*.html`、`frontend/app/*.js`、`frontend/workbench.jsx`。
- **禁止直接手改构建产物**：`app/web/index.html`、`app/web/app.js`、`app/web/agent.css`、`app/web/workbench.js`。
- **严禁引入** Tailwind CDN、外部字体 CDN 或重型第三方动画库（如 Framer Motion / GSAP）。
- **改动验证**：修改源码后运行 `npm run build:ui`，并用 esbuild 校验 `workbench.css` / `agent.css` 0 警告；如需桌面端打包同步跑 `npm run build:desktop`。遵守 `AGENTS.md` / `GEMINI.md` 中的 No Tests Policy，不创建任何测试文件。

---

## 2. 视觉层级

- 主操作使用品牌蓝 `#2856e9`，主要文字与汇总栏使用深海蓝 `#11213c`，成功状态使用薄荷色。单个平台的选中态、主要操作继续使用 `--acc` 系列。告警必须同时包含图标或文字，不能只依赖颜色。
- 工作台浅色画布 `#edf2f8`、白色内容面，深色画布与内容面使用 `appearance.css` 中的 `--bg` / `--surface`。通过留白和表面明度区分层次，不使用整页玻璃模糊。工作台主卡片半径 14px、控件 9px。
- 使用系统字体。主标题 26px，正文 13–14px，明细 12px，数字使用 `tabular-nums`。4 列指标在窄容器切为 2 列；图表和快捷操作在容器宽度不足时上下排列。
- 桌面侧栏 220px，可折叠至 72px，图标保留可访问名称。860px 及以下使用抽屉，640px 及以下平台栏换到第二行。搜索、主题和任务菜单不得遮蔽当前平台。
- 区分加载中、错误和真正的空数据。首次接入显示引导；切换平台不展示上个范围的数据。图表支持键盘访问、图例开关与逐日明细。演示数据只能来自静态预览，截图禁止使用真实客户数据。
- 保留原项目来源链接与本地数据兼容键。会员、管理员和工作台共用一个站点，角色与后端分配只能由服务端会话确定，登录凭据不得写入前端存储。

### 会员门户：表单与封面并排

`design-taste-frontend` 方向 **The split stage**，种子 `207096784`，保留品牌字体、颜色，未重抽。创作者的一次海岛取景成为四幅可切换封面；同一张图延续到工作台的首次添加账号引导。示例：[会员登录](assets/screenshots/saas-login.jpg)、[会员中心](assets/screenshots/saas-member.png)、[管理后台](assets/screenshots/saas-console.png)。后两张为隔离环境的演示账号和模拟收款配置，不会写入正式安装。

- 桌面左侧为账号表单或方案对照表，右侧插画铺满独立画框。标题与表单共享左边线。品牌、身份入口和明暗切换集中于顶部。登录后的页面使用紧凑页头，直接展示用量、订单或会员列表。
- 桌面用画面内四个缩略图切换，手机用四个可点选的位置标记，也可以左右滑动。图像说明用于屏幕阅读器。方向键、Home 和 End 可以选图，自动播放默认每 7.5 秒切换。手动选图或聚焦表单会暂停，系统开启减少动效时默认静止。
- 760px 及以下使用单独裁切的横版图片，输入项较多的表单使用较矮的画框。先加载当前封面和轻量预览，下一张图片解码完成后再切换。错误响应保留已填写的公开账号信息，密码、邀请码与验证码需重新输入。
- [四幅本地 WebP](app/web/covers/) 使用 OpenAI 图像生成工具创作并以 `cwebp -q 86` 压缩。提示词要点：竖版 4:5 海岛旅行版画，深蓝海面、薄荷色浅滩、橙色点缀、无文字。`coast` 海风取景（白帽与橙色背包的摄影师）、`train` 沿海列车、`lane` 小巷午后、`light` 灯塔入夜。不是实拍、用户作品或外部图库照片。登录、方案、邀请和管理入口各用不同起始画面，不加载第三方素材。

## 3. 动效与交互物理规范（借鉴 WWDC Fluid Interfaces / emilkowalski apple-design）

### 3.1 统一曲线 Tokens（定义于 `app/web/workbench.css` 与 `frontend/ui/motion.js`）
- `--spring-sheet: cubic-bezier(.32, .72, 0, 1)`：主流体曲线，用于浮窗展开、抽屉滑入、面板切页、卡片悬停抬起、图片缓缩放、FLIP 滑块（`260ms–380ms`）。
- `--spring-pop: cubic-bezier(.22, 1.14, .36, 1)`：轻弹性曲线，用于下拉菜单、顶部 Toast 弹入、悬浮提示胶囊、图标反馈（`200ms–320ms`）。
- 退场统一快而干脆：`140ms–180ms cubic-bezier(.4, 0, 1, 1)`，绝不拖泥带水。

### 3.2 物理方向与触感铁律
- **即时按压响应（Instant Feedback）**：所有可点击按钮、卡片、列表行在 `:active` 即刻触发缩放反馈（按钮 `scale(.95–.972)`、卡片 `scale(.98)`、整行 `scale(.992)`），不等待释放。
- **原点一致（Transform Origin）**：
  - 右下角发射的浮窗（如 `#agent-dialog`）必须以右下角发射按钮为原点展开与回收，且支持随时中断重开（`data-state="open" | "closing"` + `inert` + 超时兜底，绝不单靠 `animationend`）。
  - 下拉菜单使用 `var(--radix-dropdown-menu-content-transform-origin)`。
  - 顶部固定 Toast（`#toasts`）必须从上方微降进入、向上微收退出，不可反向从下往上飘。
- **只动画合成层属性**：动效仅驱动 `transform` 与 `opacity`，**严禁过渡 `width` / `height` / `top` / `left`** 触发布局重排；滑动指示器统一通过 `frontend/ui/motion.js` 的 `selectionMarker` 做 FLIP `transform`。
- **可中断与状态优先**：任何写入、聚焦、选中态切换都不等待动画结束；动画只是真实状态的视觉伴随。
- **无障碍兜底（强制）**：所有新增动画与玻璃效果必须同步支持 `@media (prefers-reduced-motion: reduce)`、`html[data-motion="reduced"]`、`@media (prefers-reduced-transparency: reduce)`、`html[data-transparency="reduced"]` 以及 `@media (pointer: coarse)` 下的 `44×44px` 触控热区。

---

## 4. 验收

重新构建前端与桌面资源。运行 `python -m preview.capture_screenshots` 检查 12 个隔离演示场景。另查空数据库、移动抽屉、窄屏、导航折叠、键盘焦点、深色模式、减少动态效果，以及 SaaS 登录与管理页面。

登录、邀请注册和套餐页在 Chrome 1440、768、390px 复核，并在 320×568 短屏检查登录按钮。移动端还需实测横滑、表单内暂停和系统减少动态效果。会员与运营后台截图使用隔离环境的示例数据。
