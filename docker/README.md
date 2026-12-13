# J-hub · Docker 与 1Panel 部署

J-hub 基于 [CreatorHub](https://github.com/3441293738/creatorhub)。**先核对授权范围**：[原许可第 2、3 条](../LICENSE)要求商业使用事先书面确认；向第三方提供商业 SaaS、云托管、付费代管或接口服务及改名分发，需要作者另行明确书面许可。仅有内部使用确认不等于有对外服务权。未获许可时仅用于本地个人非商业验证，不要公开仓库、镜像或站点。

| 选择一个编排 | 用途 | 初始访问地址 |
| --- | --- | --- |
| [会员系统](../docker-compose.saas.yml) | 一个站点，含会员端、管理端和独立内容工作台 | 会员 `http://localhost:18080/` · 管理员 `http://localhost:18080/admin` |
| [单机版](../docker-compose.yml) | 自用工作台，HTTP Basic 登录，无租户管理 | `http://127.0.0.1:18080` |

两份文件独立完整，**不要合并或使用同一编排名**。默认都只绑定服务器回环端口 `18080`，无需 `.env`、仓库目录或额外配置文件。会员版内置 MySQL 8.4 和 Flyway，默认使用邀请码或管理员开通，不需要另外安装数据库、配置子域名、通配证书、SMTP 或支付密钥。开放邮箱注册和收款需要另行配置。

## 1. 生成镜像

1. 在目标 GitHub 仓库启用 Actions。公开仓库请检查构建文件与日志，部署密钥和会员数据均应保留在服务器。首次可进 **Actions → Docker images → Run workflow → main**。工作流也监听 `main` 上相关文件的修改、`v*` 标签。
2. [工作流](../.github/workflows/docker-images.yml)先检查 Python 和两份编排，构建并启动 `linux/amd64` 镜像，检查认证、概览、OpenAPI、重启后的浏览器、Flyway 校验、一次性邀请码、会员访问、越权拒绝、退出和 MySQL 重启后的持久化，再通过内置 `GITHUB_TOKEN` 向 GHCR 推送 `linux/amd64` 与 `linux/arm64`。不需要把 PAT 写进仓库。若推送被拒，检查 Packages 写权限，以及同名包的 **Manage Actions access** 是否包含该仓库。
3. **会员版正式安装或更新使用固定摘要编排。** 在 GitHub 的 **Actions → Docker images** 打开目标提交的成功运行，在 **Artifacts** 下载 `j-hub-1panel-完整提交哈希`，解压得到 `docker-compose.1panel.yml`。文件在应用与 Flyway 两份镜像均成功推送后生成，固定本次发布的两个多架构摘要和检查时使用的 MySQL 摘要。请将文件与快照一起保存，GitHub 工件有保留期限。该文件不再读取 `JHUB_IMAGE` 或 `JHUB_FLYWAY_IMAGE`，其他编排变量照常生效。
   - [仓库模板](../docker-compose.saas.yml)默认引用 `ghcr.io/jacqueshuang-fresnostate/j-hub:latest` 与 `j-hub-flyway:latest`，仅用于本地验证。两个 `latest` 别名在双镜像发布和编排上传后依次更新，无法保证同时切换。自行部署模板时，同时设置 `JHUB_IMAGE` 和 `JHUB_FLYWAY_IMAGE` 为同一提交的 `sha-完整提交哈希`，并记录实际 MySQL 摘要。单机版只需替换应用镜像。核对 GitHub Packages 中两个包的可见性。
4. 这不是下载原版安装程序。预览站、桌面 Release 的发布分别由仓库变量 `JHUB_PUBLIC_PREVIEW`、`JHUB_DESKTOP_RELEASE` 控制，默认不发布；Docker 构建不需要开启这些变量。

仅本机验证，不依赖 GHCR 时，在仓库根目录执行以下命令（旧环境升级先看第 7 节）：

```bash
docker build -t j-hub:local .
docker build -f docker/Dockerfile.flyway -t j-hub-flyway:local .
export JHUB_IMAGE=j-hub:local JHUB_FLYWAY_IMAGE=j-hub-flyway:local
docker compose -p jhub-local -f docker-compose.saas.yml up -d --wait --wait-timeout 180
```

## 2. 在 1Panel 运行

- 使用支持 Docker Compose v2 和 `service_completed_successfully` 的 1Panel。服务器需能从 `ghcr.io` 拉取私有镜像，并从 Docker Hub 拉取 `mysql:8.4`。在 **容器 → 仓库** 添加 `ghcr.io`，账号为有读包权限的 GitHub 用户名，密码为仅有 `read:packages` 的 classic PAT（组织可能要求 SSO）。不要将令牌填在编排或应用密码中。
- **容器 → 编排 → 创建编排 → 编辑器**，例如命名 `jhub-saas`，会员版粘贴刚下载的 `docker-compose.1panel.yml` 全文，单机版粘贴 `docker-compose.yml` 全文。创建并等待健康检查。首次下载包括 Chromium、中文字体、Node 和 FFmpeg，在慢速网络上会花些时间。两工作区建议起步 4 核 / 8 GB，浏览器、转码和长期媒体数据按实际负载扩容。
- 在自己的电脑上建立 SSH 隧道，并保持终端打开（将 `user@server` 替换为实际 SSH 用户和主机）：

  ```bash
  ssh -N -L 18080:127.0.0.1:18080 user@server
  ```

- 在 1Panel 的**对应容器终端**中运行下列命令。两种模式的初始用户名均为 `admin`，密码随机生成，不写入构建或启动日志。

  | 模式 | 容器 | 命令 |
  | --- | --- | --- |
  | SaaS | `gateway` | `cat /var/lib/jhub/initial-admin-password` |
  | 单机版 | `j-hub` | `cat /var/lib/jhub/access-password` |

- 在自己的浏览器打开表中的初始地址。服务器端口无需放行到公网。单机版使用浏览器原生密码框；如果要轮换密码，可在容器终端执行 `python -c 'import secrets; print(secrets.token_urlsafe(24))' > /var/lib/jhub/access-password`，重启该容器并重新读取。不要在公网明文 HTTP 上传送口令。

## 3. 同一站点的管理员、主账号与子账户

| 路径 | 用途 |
| --- | --- |
| `/`、`/login` | 会员主账号和团队子账户登录，可使用登录账号或已验证的邮箱 |
| `/join`、`/plans` | 邀请码注册、查看套餐，无需 SMTP |
| `/register`、`/recover` | 开启相应邮件功能后，自助注册、重置密码 |
| `/member`、`/member/orders` | 主账号查看用量、套餐与订单 |
| `/member/team` | 主账号管理子账户、分配具体的平台账号 |
| `/workspace` | 主账号使用完整工作台，子账户使用受限工作台 |
| `/account` | 管理自己的密码和找回邮箱 |
| `/admin/plans` | 管理员配置套餐名称、价格、平台账号数、子账户名额、存储空间和每月 AI 额度 |
| `/admin`、`/admin/invites`、`/admin/orders`、`/admin/audit` | 管理员登录、会员管理、邀请码、收款和审计 |

1. 首次进入 **`http://localhost:18080/admin`**，使用 `admin` 和网关初始密码登录。设置至少 12 位新密码后，初始密码文件移除。遗忘管理员密码时仅在 `gateway` 终端执行 `python -m saas.accounts --reset-admin`，重新读取初始文件。该命令会撤销管理员会话，不会关闭已配置的动态口令。
2. **推荐：管理员 → 邀请码 → 生成邀请码**，把 `/join` 的完整网址和邀请码私下交给会员。邀请码仅显示一次，7 天内有效，用完即失效，可提前撤销。会员自行设置账号和密码。也可在「会员管理 → 新增会员」直接生成账号，交付一次性临时密码。后者首次登录必须改密。填写邮箱作为登录名不等于验证邮箱。
3. 会员主账号在**同一个站点首页**登录，从「会员中心」进入工作台。一套浏览器 Cookie 同时只保留一个身份；切换时先退出，联调可用不同浏览器配置文件。服务端从会话查出会员及其绑定的工作台，忽略客户端传入的工作区、角色、上游地址；管理员不能直接打开会员内容接口，会员不能进入后台。会话上限 12 小时；连续失败 5 次锁定 5 分钟。改密、找回密码和暂停会撤销会话。
4. 在后台侧栏选择「会员管理」，按账号、状态、套餐或到期时间筛选主账号。点击表格对应行的「管理」打开抽屉，核对会员编号、工作台和子账户用量，按需开通或续期套餐、重置密码、暂停或恢复账号。暂停主账号会同时阻止关联子账户访问并撤销会话。工作台绑定和已提交的后台任务仍保留。如需停止执行，在 1Panel 停止该主账号对应的工作台容器。
5. 从旧版邀请制或 SQLite 会员版升级时，请先按第 7 节进行停机备份和迁移。会员登录地址统一为根站点。

### 管理员直接开通套餐

1. 在「会员管理」表格点击「管理」，在抽屉中选择专业版或企业版（以后台实际配置名称为准），选择 30、90、180 或 365 天，输入管理员当前密码，点击「开通套餐」。核对会员、档位和预计到期时间后确认。无需启用收款，操作写入审计记录，不生成订单，不增加实收和付费会员数。
2. 首次开通从操作时刻起算。已有管理员开通的权益（含旧版赠送）可以续期或切换，切换后立即采用新额度，新增时间从原到期日顺延。选「取消开通，恢复免费档」将立即清除剩余开通时间。原有数据和当月已用额度保留。切换或取消前，请核对新套餐的子账户名额。
3. 暂停、工作台待分配、有效付费或有待付款订单的会员，会显示不可开通的原因。已收款的订单请在「订单管理」核销。管理员开通的会员到期前可联系管理员续期。
4. 管理员表单由单进程网关发放一次性提交凭据，30 分钟后失效。创建账号、重置密码或生成邀请码后，结果只对原会话展示一次，须在 2 分钟内打开。请在离开结果页前妥善交付。重启网关会清空未取的结果，已创建的账号、邀请码和生效的权益仍然保留。

### 团队成员与授权

1. **先分配工作台。** 主账号须已获得工作台，并持有包含可用子账户名额的套餐。管理员直接开通的套餐同样适用。主账号先在工作台添加平台账号，再到「团队成员」（`/member/team`）点击「新建子账户」。
2. **按平台账号授权。** 填写成员名称和独立登录账号，勾选具体的平台账号，输入主账号当前密码并创建。请私下交付只显示一次的临时密码。未勾选任何账号时，成员登录后只能看到「暂无授权账号」。后续选择成员，重新勾选并「保存授权」会立即替换原授权列表，全部取消勾选即可收回所有授权。
3. **验证子账户视图。** 子账户在站点首页登录，首次改密后进入受限工作台。成员只能查看已授权平台账号的统计和最近作品，修改这些账号的内部备注与标签，或对已登录的平台账号提交作品同步。修改会写入主账号的工作台。平台登录失效时，请主账号重新登录平台。子账户不能发布内容、接管浏览器、访问完整工作台接口、管理套餐订单或继续创建下级成员。
4. **管理名额。** 每个启用的子账户占一个名额，与分配给它的平台账号数量无关。暂停成员会释放名额并保留授权，恢复登录需要有空余名额。移除成员会收回该成员的全部授权并注销其登录资格，无法撤回。平台账号和已同步的作品仍归主账号管理。

**套餐到期或名额调低后**，系统在登录及后续请求中按当前名额重新检查访问权限，优先保留创建较早且仍启用的子账户。超出名额的成员暂时无法访问。主账号可暂停暂不需要访问的成员，让下一个等待名额的成员获得访问权限。降至免费档后全部子账户暂停访问，原有成员及授权保留。再次取得名额后，符合条件的已启用成员可恢复访问。请在恢复前复查授权。

![会员登录](../assets/screenshots/saas-login.jpg)

![会员中心示例（本地模拟数据）](../assets/screenshots/saas-member.png)

![管理员端示例（本地模拟数据）](../assets/screenshots/saas-console.png)

## 4. 获得明确授权后启用 HTTPS

只需 **一个域名、一张证书、一个反代**。以 `hub.example.com` 为例：

1. 将域名解析到服务器，1Panel「网站 → 反向代理」配置证书并强制 HTTPS。仅 `gateway` 反代到 `http://127.0.0.1:18080`，不要发布内部工作台端口。OpenResty 需能访问宿主回环地址。建议将 `/admin` 及 `/admin/` 下全部路径限制为运营团队 IP 或 VPN。不要拦截支付通知 `/_hub/stripe`。
2. 在 1Panel 编排环境变量中设置 `JHUB_PUBLIC_ORIGIN=https://hub.example.com`，重建编排。不能带路径。若不使用环境变量，可直接将 `gateway.environment` 里对应占位值替换为实际值。不要修改工作台的 `JHUB_WORKSPACE` 来配置域名。开启 HTTPS 后使用 `Secure`、`HttpOnly`、`SameSite=Strict` 的主机专用会话，原 HTTP 登录禁用。
3. 保留原始 Host、Origin、Cookie、Range、X-Jhub-View、Stripe-Signature 与响应 Set-Cookie。禁用跨域、页面缓存和响应缓冲。`location /` 的示例，已有指令请替换而非重复添加：

   ```nginx
   proxy_pass http://127.0.0.1:18080;
   proxy_http_version 1.1;
   proxy_set_header Host $http_host;
   proxy_set_header Connection "";
   proxy_buffering off;
   proxy_request_buffering off;
   proxy_read_timeout 3600s;
   client_max_body_size 512m;
   ```

4. 对 `/login`、`/admin/login`、`/join`、`/register`、`/recover` 和业务 API 做反代限速。网关不信任客户端上送的转发 IP，不要用任意 `X-Forwarded-For` 作为可信来源。`403` 检查角色、域名、原始 Host 和 Origin；写接口 `409` 请重新打开工作台；`503` 排查容器健康、网络和服务密钥卷。网关 `/health` 检查 MySQL 连接与初始化状态，不代表每个工作台、SMTP 或支付渠道都可用。

## 5. 管理员动态口令及 SMTP 邮箱

所有敏感配置只放在 **gateway**，不要放进 Dockerfile、Git、工作台或 YAML。推荐在 `gateway` 容器终端以 UID 10001 创建私有文件，文件名可自行调整。先按默认值启动、设置好管理员密码，再配置下列功能。保管好密钥和恢复材料。

```bash
umask 077
mkdir -p /var/lib/jhub/secrets
# 只运行一次，生成管理员的 Base32 密钥。请在私密终端查看并录入验证器，勿公开。
python -c 'import base64,secrets; open("secrets/admin-totp","x").write(base64.b32encode(secrets.token_bytes(20)).decode())'
cat secrets/admin-totp
# 下列命令会交互式读取邮件密码，不将密码本身记入命令历史。
python -c 'from getpass import getpass; open("secrets/smtp","x").write(getpass("SMTP password: "))'
```

对应 1Panel 编排环境变量示例（不需要的功能留空或关闭；修改环境变量后重新创建容器）：

```dotenv
JHUB_PUBLIC_ORIGIN=https://hub.example.com
JHUB_ADMIN_TOTP_FILE=/var/lib/jhub/secrets/admin-totp
JHUB_SMTP_HOST=smtp.example.com
JHUB_SMTP_PORT=587
JHUB_SMTP_TLS=starttls
JHUB_SMTP_FROM=service@example.com
JHUB_SMTP_USER=service@example.com
JHUB_SMTP_PASSWORD_FILE=/var/lib/jhub/secrets/smtp
JHUB_SIGNUP=true
```

- 动态口令遵循 RFC 6238（TOTP），SHA-1、30 秒、6 位。启用或轮换会撤销旧管理员会话。校准服务器时间。公开注册或 HTTPS 收款时必须配置 TOTP。
- SMTP 要求 HTTPS 站点，采用校验证书的 `starttls`（一般 587）或 `ssl`（一般 465）。配置 SMTP 后可绑定找回邮箱；`JHUB_SIGNUP=true` 另行开放邮箱注册。邮件验证码仅保存摘要，15 分钟有效，按邮箱每分钟 1 次、每小时 5 次，全站每分钟最多 30 次请求。登录名与绑定邮箱全站唯一。验证失败、重复提交、邮件投递失败不会发放权限。投递异常可查网关日志和操作审计。

## 6. 套餐、收款与退款

| 默认套餐 | 价格 | 可绑定平台账号 | 子账户名额 | 卷占用 / 上传门槛 | 每月 AI 调用 |
| --- | ---: | ---: | ---: | ---: | ---: |
| 免费版 | ¥0 | 3 | 0 | 2 GiB | 50 |
| 专业版 | ¥99 / 30 天 | 20 | 3 | 50 GiB | 2,000 |
| 企业版 | ¥399 / 30 天 | 100 | 10 | 200 GiB | 10,000 |

- 管理员登录后从侧栏进入「会员方案」（`/admin/plans`），选择一档，修改名称、30 天价格（元）、平台账号数、子账户名额、存储空间（GiB）和每月 AI 调用次数，输入当前管理员密码并保存。免费档价格和子账户名额均固定为 0。两档付费套餐的子账户名额可以分别设置为 **0–100 人**，每期价格为 5.00 至 999,999.99 元，最多两位小数。配置变更写入 MySQL 和操作审计。修改在公开方案页、会员中心和下一次额度检查时生效，原有文件、账号和已用量均保留。
- 新订单采用创建时的套餐名称和价格，已有订单保留原金额并按原金额结算。两位管理员同时编辑同一档时，以先成功提交的版本为准，另一位需刷新后重新确认。
- [Flyway V2](../saas/migrations/V2__seed_plans_and_administrator.sql) 写入初始权益。已有 1Panel 编排中的 `JHUB_PRO_CENTS` 和 `JHUB_BUSINESS_CENTS` 以人民币**分**为单位，仅用作对应档位首次在后台保存前的价格。后台保存该档后，价格从数据库读取，已保存的设置在重启后继续生效。
- 付费套餐按 30 天预付，同档续费顺延，到期自动回到免费版。会员在获得工作台且管理员开通的权益结束后可下单。会员中心在到期前 7 天提示续期，当月 AI、平台账号或存储用量达到 80% 时提醒。页面加载期间会重新核对权益与订单，若提交前权益已变更，请刷新确认。
- 平台账号在业务数据库写入事务中检查上限；AI 在工作台发起模型请求前由网关原子计次，包含助手轮次、评论生成、转写分片、文案分析、导演、媒体生成提交和非缓存配音。按北京时间每自然月重置，失败不退次，兼容性重试不另计；不是供应商 Token 账单。会员自行配置模型密钥。存储按工作台数据卷常规文件的逻辑大小统计，限制新 multipart 上传，保留读取与清理能力。**这不是磁盘硬配额**，后台采集、转码、日志及浏览器缓存仍可能增长，部署时另设文件系统容量上限及告警。
- `JHUB_PAYMENT=off` 为默认值。下面两种方式择一启用。切换前先处理所有待付款和退款，再停写备份。请分开测试、生产数据卷与商户凭据，切勿把测试订单当作实际收款。

### A. 转账后人工核销

设置 `JHUB_PAYMENT=transfer` 及 `JHUB_TRANSFER_INSTRUCTIONS`（实际收款说明，最多 800 字）。会员下单后获得应付金额和唯一订单号。未支付可关闭，待付款 24 小时后过期。管理员必须先在银行确认到账，再到「订单管理 → 核实到账」输入真实流水、**金额（分）**和当前管理员密码。退款须先在银行完成，再登记全额退款。系统只做核销，不发起银行交易。过期后到账的资金应线下核对处理。

若款项在订单创建后 24 小时内已到账、核销时订单已过期，可在「订单管理 → 补录到账」填写银行实际到账时间（北京时间）、原金额（分）、唯一收款流水、补录原因和管理员密码。系统将到账信息写入审计记录，权益从开通时或原付费到期日较晚者顺延 30 天。存在冲突订单、有效管理员开通或已核销的流水时，请先核对，避免重复开通。

### B. Stripe 托管收银台

1. 先在独立测试编排上配置测试商户。确认商户支持 CNY 卡支付，向 `https://hub.example.com/_hub/stripe` 发送 `checkout.session.completed`、`checkout.session.expired` 和 `charge.refunded` 三种事件。使用原始 HTTP 请求体，不能被代理改写。建议该收款商户专用于本系统。
2. 按邮件密码相同的方法将 API 密钥、Webhook 签名密钥分别写入 `secrets/stripe-key`、`secrets/stripe-webhook`。设置 `JHUB_PAYMENT=stripe`、`JHUB_STRIPE_KEY_FILE=/var/lib/jhub/secrets/stripe-key`、`JHUB_STRIPE_WEBHOOK_SECRET_FILE=/var/lib/jhub/secrets/stripe-webhook`，配置 HTTPS 与管理员 TOTP 后重建。
3. 会员下单并跳转 Stripe。系统不处理卡号，不信任浏览器支付返回页。网关校验 5 分钟时间窗、HMAC、环境、Checkout 会话、订单号、币种、金额、支付状态及流水后才发放权益。重复事件不会重复续期。全额退款按剩余有效订单重算订阅；部分退款更新实收，不撤销权益。签名错误或金额不符不会入账；乱序事件可能返回 503，请检查商户重试和对账。未实现自动续扣、自动开票或争议仲裁。
4. 确保密钥有 Checkout Sessions 创建和读取权限。网关每轮最多重查 20 笔创建超过 2 分钟且已保存收银台会话的待付款订单，轮次间隔 5 分钟。也可在「订单管理 → 重查 Stripe」输入管理员密码立即核对一笔。查单和支付通知使用相同的校验与防重逻辑。仅在确认已付款或已过期后更新订单，查单失败保留原状态。退款仍需接收退款通知。

## 7. 数据库、容量与离线恢复

### 初始化与日常升级

1. `db-init` 不联网，首次启动生成数据库管理员、迁移和运行账号各自的随机密码。重复执行不会覆盖。`mysql-config` 供数据库初始化，`flyway-secret` 保存迁移凭据，`portal-state` 保存网关凭据、实例标识和网关密钥。缺卷时应恢复原卷，不能单独重置。
2. MySQL 8.4 使用 `mysql-data` 持久化会员、密码校验值、会话摘要、邀请码、工作台绑定、套餐、订单、支付事件、AI 用量和审计。它只接入内部 `db` 网络，**不暴露宿主机 3306**，要求 TCP 连接使用 TLS。内置编排使用 MySQL 自动生成的证书，客户端加密但不验证服务器身份；跨主机或使用外部数据库时还须设置可信 CA、启用主机名验证并同步配置 JDBC 和网关。
3. MySQL 健康后，`flyway` 按版本执行[迁移脚本](../saas/migrations)。V1 建表和约束，V2 初始化免费、专业、企业套餐及管理员记录，V3 授予运行账号必要的读写权限，V4 加入套餐版本和订单名称快照，V5 增加主账号与子账户关系、套餐名额及平台账号授权表。历史由 `flyway_schema_history` 记录。脚本命名或校验和不符会阻止网关启动。不要编辑已部署的迁移，后续变更应新增 `V6__描述.sql` 等脚本并重建配套镜像。禁用 `clean`，不要以清库方式修复校验失败。
4. 迁移成功后，各工作台才能启动，随后启动 `gateway`。迁移失败时检查 Flyway 日志，保持整套编排停机。此顺序依赖 Compose 的 `up`，单独重启容器不会重做迁移。全新部署在此时生成一次性管理员密码，SQL 不含固定口令。默认应有 `mysql`、`gateway`、`team-a`、`team-b` 四个健康服务；**`db-init` 和 `flyway` 完成后退出，`Exited (0)` 是正常状态**。升级时先停止整套编排并备份，再用新版本的固定摘要文件更新原编排，保留工作台数量、逻辑卷和配置。已经扩容的项目应先按原规模重新生成编排。

下文以宿主机上的固定摘要文件为例。请按实际部署替换项目名、文件名和变量。部署后可在宿主机检查运行状态和迁移结果。

```bash
docker compose -p jhub-saas -f docker-compose.1panel.yml ps -a
docker compose -p jhub-saas -f docker-compose.1panel.yml logs --tail=30 flyway
docker compose -p jhub-saas -f docker-compose.1panel.yml run --rm --no-deps flyway validate
```

### V5 升级与回滚

[Flyway V5](../saas/migrations/V5__team_accounts.sql) 保留既有会员的主账号身份和工作台绑定，新增 `owners.parent_slot`、`plans.seats` 与 `team_access`。迁移按套餐代码初始化 `free`、`pro`、`business` 的子账户名额为 0、3、10，保留已有自定义套餐名称、价格和其他额度。迁移不会自动创建子账户。

1. **升级前**，停止写入和整套编排，按下文备份同一时间点的所有卷。保存旧版本的实际编排、环境变量、外部密钥、应用、Flyway 和 MySQL 镜像。完成隔离恢复演练后再升级。
2. **升级时**，从同一次成功构建的 **Docker images → Artifacts** 下载固定摘要编排。在 1Panel 编辑原编排，保留项目名、所有工作台和对应卷。确认 `db-init`、`gateway` 及全部 `team-*` 使用同一新版应用镜像，`flyway` 使用该次构建的配套迁移镜像。按完整编排重建并启动。只替换网关会遗漏数据库迁移和工作台的团队接口。
3. **开放访问前**，核对 Flyway 日志及 `validate` 结果，确认已迁移到 V5 或后续版本。检查「会员方案」中的名额和既有工作台绑定。用测试主账号给子账户仅分配一个平台账号，验证成员只看得到该账号，再撤销授权并刷新受限工作台确认结果。
4. **需要回滚时**，先停写并保存当前状态。旧网关不了解子账户权限，请勿将旧镜像直接接入迁移后的数据库。用升级前的整套镜像、编排和快照在新项目中恢复，验证后再切换。恢复到旧快照会丢失该时间点之后的变更，切换前请先核对新增会员、订单、授权和已执行任务。不要通过删除 V5 记录、手工删列或执行 `clean` 回退。

### 从旧版会员库升级

旧版先停机，使用**旧版**备份工具或在 1Panel 整套备份卷和编排；确认快照可用后，保留原项目名、服务名、工作台配置和全部原卷，应用新编排。首次连接全新 MySQL 时，网关会检查 `portal-state` 中旧的 `portal.sqlite3`（版本 0–2），以只读方式一次性迁入账号、密码校验值、工作台绑定、邀请码、已有订单、支付事件、权益、用量与审计。没有套餐的旧账号默认免费版。原密码继续有效，**旧会话和邮件验证码不迁入**。仅在首次初始化时导入，原文件保留但不再接收写入，MySQL 不可用时不会回退到 SQLite。

若导入失败，检查网关日志并恢复匹配的旧环境，不要删除数据库卷或实例标识。不要在新系统已有写入后直接切回旧库。旧格式快照必须先用原镜像、原编排与原工具在隔离环境还原，再执行升级。

### 工作台与容量

- 每个主账号的工作台使用独立的 `state-*` 卷保存 `data/creatorhub.db`（SQLite 内容库）、浏览器、媒体、配置与日志，内部凭据存放在对应的 `key-*` 卷。网关不挂载工作台业务卷或 Docker socket。工作台不映射宿主机端口，且不接入会员数据库网络。已绑定的工作台拒绝其他会员标识，不得手工将数据卷重新分配。
- 默认提供**两个隔离工作台**，可分别分配给两个主账号。子账户共用所属主账号的工作台和套餐总额度，不新增容器或卷。超出工作台容量的主账号仍可登录会员中心，待分配的活跃主账号会在新增容量后按注册顺序自动绑定。扩容脚本只生成编排，不控制宿主机。在安装了 Python 和项目依赖的源码环境中，可用以下命令生成包含 4 个工作台的编排。

  ```bash
  python docker/expand.py 4 --file docker-compose.1panel.yml > jhub-expanded.yml
  docker compose -f jhub-expanded.yml config -q
  ```

  在原 1Panel 编排中更新 YAML，保留项目名、镜像版本、环境变量和所有旧卷。若原编排有定制，使用 `--file 原编排文件` 作为输入，不要覆盖输入文件。检查主机 CPU、内存、磁盘与 Docker 网络地址池余量。每个已分配工作台的主账号占用一组容器资源，增加子账户名额无需扩容工作台。

### 备份和还原到新项目

升级前停止写入并停止全部服务，**用 `stop` 保留容器，不要用 `down`**。默认共 8 个卷，每增加一个工作台再增加两个卷。备份必须同时包含所有逻辑卷、实际编排、环境变量、外部密钥以及可还原的原始镜像。快照包含敏感数据，应存放在加密介质上并限制访问。校验和只用于识别损坏。

在安装了 Docker CLI 和 Python 3 的宿主机运行 [snapshot.py](snapshot.py)。脚本读取停机网关的 `JHUB_WORKSPACES`，逐项核对服务标识、镜像 ID 和各卷的真实挂载位置。工作台必须使用标准 `team-*` 名称、对应的 `key-*` 和 `state-*` 卷，且与网关使用同一应用镜像。缺少整对卷、挂错卷或混用版本都会中止。只打包常规文件和目录，跳过符号链接。

```bash
# 替换为实际项目名和加密存储路径。快照目录必须还不存在。
docker compose -p jhub-saas -f docker-compose.1panel.yml stop
IMAGE=$(docker inspect -f '{{.Image}}' "$(docker compose -p jhub-saas -f docker-compose.1panel.yml ps -aq gateway)")
python3 docker/snapshot.py backup jhub-saas /secure/jhub-snapshot --image "$IMAGE"
```

新快照 v3 记录工作台清单及每个服务的镜像 ID。可读取 v2 快照，该格式只保存网关、MySQL 和 Flyway 三个镜像 ID，无法追溯当时每个工作台的版本。恢复时仍核对目标项目全部挂载和镜像。MySQL 为停机物理快照，使用相同架构和原镜像。还原前请先在隔离环境完成下一节的演练。

### 离线演练

使用备份时的编排文件，在独立主机或隔离环境选择**全新项目名**。先准备原镜像、Python 3.9+ 和 PyYAML（项目依赖已包含）。[deployment.py](deployment.py) 生成的演练编排不映射端口，仅使用内部数据库网络，工作台没有网络。只运行 Flyway 校验、工作台 SQLite 只读检查和网关恢复检查。不会启动 Web 服务、调度器、Webhook、SMTP 或收款流程。演练不会验证实际发布或支付功能。

```bash
# 仅创建空容器与新卷，不启动。请勿套用生产项目名。
python3 docker/deployment.py drill docker-compose.1panel.yml > jhub-drill.yml
docker compose -p jhub-drill -f jhub-drill.yml config -q
docker compose -p jhub-drill -f jhub-drill.yml create
IMAGE=$(docker inspect -f '{{.Image}}' "$(docker compose -p jhub-drill -f jhub-drill.yml ps -aq gateway)")
python3 docker/snapshot.py restore jhub-drill /secure/jhub-snapshot --image "$IMAGE"
```

若使用 1Panel 原生卷备份，以上最后一条 `restore` 改用下一节的还原和标记操作。确认还原成功后再执行以下命令。

```bash
docker compose -p jhub-drill -f jhub-drill.yml up -d gateway
docker compose -p jhub-drill -f jhub-drill.yml wait gateway
docker compose -p jhub-drill -f jhub-drill.yml ps -a
docker compose -p jhub-drill -f jhub-drill.yml logs --tail=30
docker compose -p jhub-drill -f jhub-drill.yml stop
```

检查各校验容器均以 `Exited (0)` 结束、`sessions` 和 `mail_codes` 为 0、会员与订单数量符合备份时记录，并抽查媒体文件。演练会在副本中撤销旧会话和验证码。正式切换请从原始备份再次还原到新项目，不要直接使用演练项目。

### 1Panel 原生卷还原与正式切换

1. 如果使用 1Panel 备份，须在同一次停机期间备齐所有卷。按原编排先用 `docker compose -p 新项目名 -f 编排文件 create` 创建独立空卷和停止状态的容器。**不要先启动编排**。在 1Panel 将各卷分别还原到新项目下对应的逻辑卷，禁用还原后自动启动，逐项核对原镜像版本。
2. 1Panel 直接还原的卷缺少撤销标记。首次启动前在宿主机执行下面的命令，示例使用演练项目名，正式切换时改为正式还原项目及其文件。命令只写入网关卷的 `revoke-on-restore` 标记。网关初始化会在处理请求前撤销旧会话和验证码。原生卷还原没有脚本生成的清单，需要人工核对原始镜像与数据。使用 `snapshot.py restore` 时脚本已自动标记，无需重复。

```bash
IMAGE=$(docker inspect -f '{{.Image}}' "$(docker compose -p jhub-drill -f jhub-drill.yml ps -aq gateway)")
python3 docker/snapshot.py mark-restore jhub-drill --image "$IMAGE"
```

3. 使用脚本正式还原时，将演练步骤中的项目名换成**新的正式项目名**，`jhub-drill.yml` 换成**备份时的正式编排**，只执行 `create`、读取镜像 ID 和 `restore`。核对还原结果、账号绑定与待发任务，确认旧实例已停机后再用正式编排执行 `up -d --wait`。登录管理后台查看审计中的“从备份恢复并撤销会话和验证码”，确认还原前的会话已失效。不要同时启动两份存在真实发布任务的快照。不要对生产项目执行 `down -v`。

## 8. 对外服务前的必要检查

- 获得上游书面授权，核实隐私政策、内容平台规则、个人数据处理、支付商户、退款和税务要求。先用测试商户及受控邮箱完成真实集成验收，逐项检查会员注册、登录、找回、到期、回调重试、退款、上传与数据隔离。
- 单机 Docker 不是强租户安全边界。受信宿主机或专用虚拟机上运行，禁止对公网开放管理服务和工作台端口。在宿主机或云网络对网关与工作台实施**出站隔离**，阻断云元数据、管理网、宿主机与其他内网，只放行必要的同组网关通信和业务外联。原工作台支持代理、下载、Webhook、AI 等自定义外部地址，登录不能替代网络策略。按负载配置流量、硬盘限额、告警、日志脱敏、数据保留和定期恢复演练，完成独立安全评估后再接纳不受信任的公众。
- Xvfb 不是远程桌面。依赖本地微信、人工操作服务器浏览器、宿主机证书、文件管理器、外部指纹浏览器、桌面 GPU 或本机 MCP 的功能不会自动变成云端能力。不能保证所有内容平台接受服务器登录和发布。
