# J-hub 的 Glasswork 材质

采用 Glasswork v1.1.0，固定提交 `2fb84e9cda31b83c83ec325dcc1451324b352c2e`，按 MIT 许可分发。本地构建同时输出 CSS、JS 和许可证。[上游安装说明](https://raw.githubusercontent.com/kubai087/glasswork/main/INSTALL.md) · [对应源码](https://github.com/kubai087/glasswork/tree/2fb84e9cda31b83c83ec325dcc1451324b352c2e) · [许可证](LICENSE.txt)

在需要透出媒体或滚动内容的表面标注 `data-glasswork`。材质使用原组件的尺寸、字体和圆角。页头主题决定深浅墨色；在自有轮播插画上，取样还会按实际裁切调整饱和度和色调。门户在触控按钮内使用独立装饰层，以保持手机上的操作范围。

Chromium 使用 SVG 九切片折射；小于 32 CSS 像素的表面以及 Safari、iOS 和 Firefox 使用 CSS 背景滤镜。业务媒体可包含跨域图片、视频和混合图层，这里采用浏览器原生的背景合成。启用系统减少透明度、工作台减少透明度选项或强制颜色时，改用实色。可见组件各自持有镜片，移出视区或卸载时释放，最近使用的位移贴图可复用。动态 SVG 使用外部样式类，生成的位图由 `img-src` 中的 `blob:` 加载。

## 构建

在仓库根目录执行 `npm run build:ui` 和 `npm run build:desktop`。工作台、SaaS 网关、指南预览和桌面启动器均从本地加载素材。

## 管理端、会员端与工作台控件

管理端与会员端复用登录页的灯塔插画。导航、统计、额度和覆盖插画的面板通过 `data-glasswork` 接入材质。可通过 `--gw-blur` 调整模糊半径，默认值为 2px。控件密集的菜单提高了底色的不透明度，工作台的筛选、分组和日期弹层随打开与关闭加载或释放镜片。

纯色背景上的输入框使用实色底、描边与焦点环。管理端保留原生 `select` 的值、标签和表单提交行为。支持 `appearance: base-select` 的桌面浏览器在弹出的选项层显示选中标记与 CSS 玻璃效果。触摸屏和不支持自定义选项层的浏览器使用系统选择器。

### 本轮改动清单

| 用途 | 文件 |
| --- | --- |
| 登录后页面、导航、统计图标、搜索与表单 | `saas/pages.py`、`saas/console.css`、`saas/portal.css`、`saas/forms.css` |
| 共享玻璃材质与说明 | `frontend/glasswork/material.css`、`frontend/glasswork/README.md` |
| 工作台输入框、下拉、日期、提示与分组 | `app/web/studio.css`、`frontend/app/02-ui-controls.js`、`frontend/app/05-accounts.js`、`frontend/ui/primitives.jsx` |
| 工作台顶栏、任务抽屉、设置保存栏、命令搜索与返回顶部 | `frontend/html/01-shell-header.html`、`frontend/html/05-settings.html`、`frontend/html/08-modals-scripts.html` |
| 账号和推荐流批量工具栏 | `frontend/matrix/account-matrix.jsx`、`frontend/matrix/feed-collections.jsx` |
| Web 与桌面构建产物 | `app/web/index.html`、`app/web/app.js`、`app/web/workbench.js`、`app/web/glasswork.css`、`desktop/web/glasswork.css` |

## 首次接入涉及的文件

下列路径均相对于仓库根目录。

| 用途 | 文件 |
| --- | --- |
| 共享实现、构建、说明与 MIT 声明 | `frontend/glasswork/client.js`、`frontend/glasswork/material.css`、`frontend/glasswork/build.mjs`、`frontend/glasswork/vendor/lens.js`、`frontend/glasswork/vendor/adapt.js`、`frontend/glasswork/LICENSE.txt`、`frontend/glasswork/README.md` |
| 会员门户的画面控件与静态资源路由 | `saas/pages.py`、`saas/portal.css`、`saas/gateway.py` |
| 工作台入口、构建及材质上的文字颜色 | `frontend/html/01-shell-header.html`、`frontend/build.mjs`、`app/web/studio.css` |
| 工作台菜单、通知、监控封面与灯箱 | `frontend/ui/primitives.jsx`、`frontend/app/01-core-modals.js`、`frontend/app/11-share-notifications.js`、`frontend/app/13-monitors-contents.js`、`frontend/app/14-watches-lightbox.js` |
| 账号菜单、趋势提示、推荐流与素材库 | `frontend/matrix/account-matrix.jsx`、`frontend/matrix/overview-widgets.jsx`、`frontend/matrix/feed-collections.jsx`、`frontend/matrix/media-hub.jsx` |
| 二创画布、分镜、原片对比与图集 | `frontend/matrix/remix-canvas.jsx`、`frontend/matrix/remix-storyboard.jsx`、`frontend/matrix/remix-compare-modal.jsx`、`frontend/matrix/remix-stage.jsx` |
| 桌面启动器与资源白名单 | `frontend/desktop/app.jsx`、`frontend/desktop/build.mjs`、`frontend/desktop/index.html`、`frontend/desktop/style.css`、`desktop/web_shell.py` |
| 指南和静态预览 | `guide/index.html`、`guide/guide.css`、`preview/build_preview.py` |
| 工作台与门户构建产物 | `app/web/index.html`、`app/web/app.js`、`app/web/workbench.js`、`app/web/glasswork.js`、`app/web/glasswork.css`、`app/web/glasswork-LICENSE.txt` |
| 桌面构建产物 | `desktop/web/index.html`、`desktop/web/app.js`、`desktop/web/app.css`、`desktop/web/glasswork.js`、`desktop/web/glasswork.css`、`desktop/web/glasswork-LICENSE.txt` |
| 本地界面截图 | `assets/screenshots/saas-login.jpg` |
