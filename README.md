# Pioneer Portal 部署与迁移说明

本文档专门用于说明如何把 [`pioneer-portal`](../pioneer-portal/README.md) 迁移到远端服务器，并说明：

- 迁移后哪些配置必须修改
- 如何与远端已有的 [`cli-proxy-api`](../cliproxyapi/cli-proxy-api) 协同工作
- 什么情况下需要修改远端 CLIProxy
- 上线后的推荐部署方式与排障方法

---

## 1. 先说结论

### 1.1 [`pioneer-portal`](../pioneer-portal/README.md) 一定要改什么

迁移到远端后，至少需要修改这些内容：

1. Django 环境变量
2. 数据库连接信息
3. 允许访问的域名 / IP
4. 供门户拉取 usage 的 CLIProxy 管理接口地址
5. 静态文件与运行方式（开发模式不能直接当生产模式长期跑）

### 1.2 远端的 [`cli-proxy-api`](../cliproxyapi/cli-proxy-api) 要不要改

**分情况：**

- 如果远端 CLIProxy **已经稳定运行**，并且你只想让门户读取它的 usage / 管理接口，**通常不用改 CLIProxy 主程序本体**。
- 你只需要确认：
  - CLIProxy 正在运行
  - 管理接口可访问
  - 返回的数据格式和门户当前读取逻辑兼容
- 只有在以下情况才需要改远端 CLIProxy：
  1. 管理接口端口不对
  2. 管理接口路径不是门户当前使用的路径
  3. 远端没开启管理接口
  4. usage 返回格式和门户解析逻辑不一致

也就是说，**优先改门户配置，不要先动远端 CLIProxy 代码**。

---

## 2. 迁移前，你应该准备什么

建议远端至少具备：

- Linux 服务器
- Python 3.10+ 或 3.11
- PostgreSQL
- Nginx（推荐）
- systemd（推荐）

你计划把 [`pioneer-portal`](../pioneer-portal/README.md) 推到 GitHub，再拉到远端，这个流程是对的。

建议远端目录类似：

```text
/home/youruser/
├── pioneer-portal/
├── cli-proxy/
│   ├── cli-proxy-api
│   └── config.yaml
└── venvs/
    └── pioneer-portal-venv/
```

其中：

- [`pioneer-portal`](../pioneer-portal/README.md) 放新门户代码
- [`cli-proxy-api`](../cliproxyapi/cli-proxy-api) 继续作为远端代理主程序
- Python 虚拟环境建议**单独放**，不要再放旧目录里，避免以后误删

---

## 3. 迁移到远端的标准步骤

## 3.1 拉取代码

在远端服务器执行：

```bash
git clone <你的 GitHub 仓库地址> pioneer-portal
cd pioneer-portal
```

## 3.2 创建虚拟环境并安装依赖

```bash
python3 -m venv /home/youruser/venvs/pioneer-portal-venv
source /home/youruser/venvs/pioneer-portal-venv/bin/activate
pip install -r requirements.txt
```

## 3.3 准备环境变量

如果仓库中有 [`.env.example`](../pioneer-portal/.env.example)，先复制：

```bash
cp .env.example .env
```

然后重点修改以下配置。

---

## 4. 迁移后 [`pioneer-portal`](../pioneer-portal/README.md) 必须改的配置

## 4.1 Django 基础配置

至少保证这些变量正确：

- `DJANGO_SECRET_KEY`
- `DJANGO_DEBUG=False`
- `DJANGO_ALLOWED_HOSTS`
- `DJANGO_CSRF_TRUSTED_ORIGINS`

例如：

```env
DJANGO_SECRET_KEY=换成你自己的强随机字符串
DJANGO_DEBUG=False
DJANGO_ALLOWED_HOSTS=your-domain.com,server-ip,127.0.0.1
DJANGO_CSRF_TRUSTED_ORIGINS=https://your-domain.com,http://server-ip
```

如果这些不改，常见问题包括：

- 无法通过域名访问
- CSRF 403
- Debug 页面暴露

---

## 4.2 数据库配置

你需要让远端门户连接自己的 PostgreSQL，而不是本地开发数据库。

确保：

- 数据库已创建
- 用户有权限
- `.env` 中数据库主机、端口、库名、用户名、密码正确

迁移后执行：

```bash
python manage.py migrate
python manage.py createsuperuser
```

如果你已经有数据迁移方案，也可以导入旧数据后再启动。

---

## 4.3 最关键配置：CLIProxy 管理接口地址

门户通过管理接口上的用量队列取数，见 [`fetch_usage_queue_events()`](usage/services.py:737)：

- `http://127.0.0.1:8317/v8/management/observability/usage/queue`（首选）
- `http://127.0.0.1:8317/v0/management/usage-queue`（旧构建的兼容别名，仅在首选返回 404 时回退）

所以迁移后必须确认两件事：

1. 远端 CLIProxy 的管理接口是不是也监听在 `127.0.0.1:8317`
2. `CLIPROXY_MANAGEMENT_KEY` 是否对这两个路径可用（`curl` 带 key 能返回 200）

这个队列是**消费式**的：取走即删，并且超出 `redis-usage-queue-retention-seconds`
的事件会被内核丢弃。因此必须由 `pioneer-portal-usage-sync.timer` 每 30 秒抽取一次，
参见 [`USAGE_SYNC_RELEASE.md`](deployment/gateway/USAGE_SYNC_RELEASE.md)。只把页面打开当作
同步触发点，会漏掉两次访问之间的绝大部分请求。

### 推荐部署关系

如果 CLIProxy 和门户在**同一台服务器**：

- CLIProxy 管理接口建议继续只监听本机，例如：`127.0.0.1:8317`
- 门户服务本机访问它即可

如果 CLIProxy 和门户在**不同服务器**：

- 需要把门户配置改成 CLIProxy 所在服务器地址
- 同时做好防火墙 / 反向代理 / 白名单控制

### 推荐原则

优先改门户读取地址，不优先改 CLIProxy 程序。

---

## 5. 怎么判断远端 CLIProxy 要不要改

## 5.1 不需要改的情况

如果远端 CLIProxy 满足以下条件，就**不需要修改 CLIProxy**：

1. 代理功能正常
2. 管理接口可用
3. 访问下面地址有返回：

```bash
curl http://127.0.0.1:8317/v0/management/usage
```

4. 返回数据字段能被 [`usage/services.py`](usage/services.py) 正常解析

这种情况下，你只需要让 [`pioneer-portal`](../pioneer-portal/README.md) 对准这个地址即可。

## 5.2 需要改的情况

只有这些情况才建议改远端 CLIProxy：

### 情况 A：管理接口根本没开

表现：

- 门户一直报连接拒绝
- `curl` 管理接口失败

这时要检查远端 CLIProxy 的配置文件 [`config.yaml`](../cliproxyapi/config.yaml) 是否开启管理接口。

### 情况 B：端口不是 `8317`

如果远端实际监听的是其他端口，比如 `9000`，那就：

- 要么改门户配置
- 要么改 CLIProxy 配置统一端口

**优先建议改门户配置。**

### 情况 C：路径不一致

如果远端提供的是别的路径，而不是：

- `/v0/management/usage`

那就需要：

- 修改门户的对接地址
- 或修改 CLIProxy 的管理路由

仍然建议**优先改门户**。

### 情况 D：返回 JSON 结构不同

如果远端 CLIProxy 版本和你现在本地用来适配的版本不同，返回字段可能不一样。

这时通常要调整的是门户里的解析逻辑：

- [`normalize_queue_event()`](usage/services.py:761)
- [`normalize_usage_record()`](usage/services.py:92)
- [`resolve_related_objects()`](usage/services.py:120)
- [`fetch_usage_queue_events()`](usage/services.py:737)

而不是先去动 CLIProxy 主体。

---

## 6. 推荐你在远端做的验证顺序

## 6.1 先验证 CLIProxy 本身

先在远端确认代理服务活着：

```bash
ps -ef | grep cli-proxy-api
ss -ltnp | grep 8317
```

然后验证管理接口：

```bash
curl http://127.0.0.1:8317/v0/management/usage
```

### 如果返回正常

说明 CLIProxy 基本不用动。

### 如果连接拒绝

说明：

- 要么 CLIProxy 没启动
- 要么管理接口没开
- 要么端口不对

这个时候才去看远端的 [`config.yaml`](../cliproxyapi/config.yaml)。

---

## 6.2 再验证门户数据库

```bash
python manage.py migrate
python manage.py check
python manage.py createsuperuser
```

如果 [`python manage.py check`](manage.py:1) 能过，说明 Django 项目基础没问题。

---

## 6.3 再验证门户能否拉到 usage

登录门户后，观察：

- 首页
- [`/dashboard/public/`](templates/dashboard/public_dashboard.html)
- [`/dashboard/admin/`](templates/dashboard/admin_dashboard.html)
- [`/usage/sync/status/`](usage/views.py:53)

如果这里报错，优先看：

- CLIProxy 管理接口连通性
- 门户环境变量中的管理接口地址

---

## 7. 生产环境推荐部署方式

不要长期直接使用：

```bash
python manage.py runserver 0.0.0.0:8002
```

推荐使用：

- Gunicorn + systemd
- Nginx 反向代理

## 7.1 Gunicorn 示例

```bash
gunicorn lab_portal.wsgi:application --bind 127.0.0.1:8002
```

## 7.2 Nginx 反代示例思路

Nginx 对外监听 80/443，然后反向代理到：

- `127.0.0.1:8002`

静态文件由 Nginx 直接托管。

---

## 8. 是否要把远端 CLIProxy 和门户放在一起

推荐：**可以在同机部署，但分目录管理。**

例如：

- CLIProxy：`/opt/cliproxy/`
- Portal：`/opt/pioneer-portal/`

这样好处是：

1. 门户升级不影响 CLIProxy 主程序
2. CLIProxy 升级也不影响门户代码
3. 出问题时更容易排查

---

## 9. 你迁移后大概率需要手工改的地方清单

下面是一份真正落地时的 checklist：

### 门户侧必须检查

- [ ] GitHub 代码已拉到远端
- [ ] Python 虚拟环境已建立
- [ ] 依赖已安装
- [ ] `.env` 已配置
- [ ] PostgreSQL 已准备好
- [ ] 执行过 [`python manage.py migrate`](manage.py:1)
- [ ] 执行过 [`python manage.py check`](manage.py:1)
- [ ] 已创建管理员账号
- [ ] 静态文件已处理
- [ ] Gunicorn / systemd / Nginx 已配置

### CLIProxy 侧必须检查

- [ ] [`cli-proxy-api`](../cliproxyapi/cli-proxy-api) 正在远端运行
- [ ] [`config.yaml`](../cliproxyapi/config.yaml) 配置正确
- [ ] 管理接口可以从门户所在机器访问
- [ ] `/v0/management/usage` 返回正常

---

## 10. 关于“远端 cliproxy 是否需要修改”的最终建议

最终建议非常明确：

### 优先级 1：先不改远端 CLIProxy 代码

先做这些：

1. 启动远端 CLIProxy
2. 确认管理接口地址
3. 修改门户配置去对接它

### 优先级 2：只有接口不兼容时，才改门户解析逻辑

优先改：

- [`usage/services.py`](usage/services.py)

因为这属于适配层，风险更小。

### 优先级 3：最后才考虑改 CLIProxy 本体

只有当远端版本过老、根本不提供当前所需管理能力时，再考虑升级或修改 CLIProxy。

---

## 11. 迁移完成后的首轮自测命令

你把代码传上远端后，建议按下面顺序测试：

```bash
cd /path/to/pioneer-portal
source /path/to/venv/bin/activate
python manage.py check
python manage.py migrate
curl http://127.0.0.1:8317/v0/management/usage
python manage.py runserver 0.0.0.0:8002
```

然后浏览器验证：

- `/`
- `/accounts/login/`
- `/dashboard/public/`
- `/dashboard/admin/`
- `/usage/sync/status/`

---

## 12. 你现在这套项目在远端最可能遇到的坑

结合你当前本地现象，远端最容易出现的是：

### 坑 1：CLIProxy 管理接口没开

表现：

- [`/usage/sync/status/`](usage/views.py:53) 报 500
- 日志里出现 `Connection refused`

### 坑 2：门户能启动，但拉不到 usage

表现：

- 页面能打开
- 仪表盘没数据或自动同步报错

### 坑 3：域名能打开，但表单提交 403

表现：

- 登录页可开
- 登录 / POST 操作失败

一般是：

- `DJANGO_ALLOWED_HOSTS`
- `DJANGO_CSRF_TRUSTED_ORIGINS`

没配好。

### 坑 4：静态文件丢失

表现：

- 页面有 HTML，但没样式
- 图片不显示

这通常是 Nginx 静态文件或 Django static 配置没处理好。

---

## 13. 推荐的最终部署思路

最推荐你采用下面的架构：

1. 远端保留已有 [`cli-proxy-api`](../cliproxyapi/cli-proxy-api)
2. 新建独立目录部署 [`pioneer-portal`](../pioneer-portal/README.md)
3. 门户通过本机地址读取 CLIProxy 管理接口
4. 不改 CLIProxy 主逻辑，优先改门户适配配置
5. 用 Gunicorn + Nginx 托管门户

这套方式风险最低，也最容易持续维护。

---

## 14. 一句话结论

把 [`pioneer-portal`](../pioneer-portal/README.md) 移植到远端后，**重点修改的是门户的环境变量、数据库配置和 CLIProxy 管理接口地址；远端 [`cli-proxy-api`](../cliproxyapi/cli-proxy-api) 通常不需要改代码，只需要确认它的管理接口确实可用。**

---

## 15. 每日 Token 额度与模型价格

### 15.1 额度从哪来

每位成员的每日额度按下面的顺序解析，先命中先用：

1. `users.Profile.daily_token_quota`（管理员在“成员列表”里单独设定，单位 token）；
2. 留空时用 `core.SiteSettings.daily_token_quota_default`（“站点设置 → 每日 Token 额度”，单位 M token，默认 200）；
3. 两者都取不到时回落 `quota.services.DEFAULT_DAILY_TOKENS`（200,000,000）。

计量口径是 `UsageLog.total_tokens`（prompt + completion），按 `Asia/Shanghai` 的自然日切分，只统计 `user` 非空的记录。

### 15.2 超额之后

`core.SiteSettings.quota_enforcement` 有三档：

- `block`（默认）：把该成员在门户里登记的所有启用密钥从内核 `api-keys` 里摘掉，成员随即收到 401；次日本地时间 00:00 用量归零后自动加回。成员名下有多把密钥时一把都不留，避免“换一把继续用”。

成员被限额期间不能自助更换密钥（换 key 等于换一把能用的凭证），会被提示次日 0 点后重试；管理员在用户编辑页改绑的密钥在限额期间只写入门户，等额度恢复时由同一轮检查把当时真正生效的那把写回内核。
- `warn`：只在页面上标红，不阻断。
- `off`：完全不检查。

管理员同样受额度约束，但可以随时在门户里把自己的额度调高，不会把自己锁死。

### 15.3 检查节奏与代价

检查挂在既有的用量同步命令里，每 30 秒一次：

```bash
/srv/pioneer-portal/.venv/bin/python manage.py sync_cliproxy_usage   # 需要跳过额度检查时加 --skip-quota
```

一次检查是一条走索引的聚合查询（生产实测 0.2 ms，Django 封装约 3 ms），只有状态发生翻转时才会调用内核管理接口：

- `GET /v0/management/api-keys`
- `DELETE /v0/management/api-keys?value=<key>`（摘掉）
- `PATCH /v0/management/api-keys` with `{"old": "", "new": "<key>"}`（加回；`old` 不存在时是追加语义）

绝不使用 `PUT` 整表覆盖，避免并发下清空别人的密钥。

### 15.4 模型价格

价格存在 `dashboard.ModelPricing`，单位是“元 / 百万 token”，共五档：输入、输出、缓存读、缓存写、长缓存写（Claude 1h / GPT 12h）。改名后的渠道前缀（如 `deepseek/deepseek-v4.1-flash`）会回退到裸模型名查价。

一键按各家公开牌价覆盖价格表：

```bash
/srv/pioneer-portal/.venv/bin/python manage.py apply_market_prices --dry-run   # 先看
/srv/pioneer-portal/.venv/bin/python manage.py apply_market_prices             # 再写
```

- 智谱、月之暗面、DeepSeek 直接按人民币原价填写，不做换算；DeepSeek 取高峰时段价（V4.1 Flash 输入 2 元 / 输出 8 元 / 缓存命中 0.04 元）。
- Anthropic、OpenAI、Google、xAI 按美元牌价 × 7.1 换算。缓存读价取各家的缓存命中价（Anthropic / OpenAI 为输入价的 10%，Gemini 约 5%）。
- 缓存**写**价格单独一列，因为各家不一样：Anthropic 5 分钟 TTL 1.25 倍输入价、1 小时 TTL 2 倍；OpenAI 30 分钟 1.25 倍、12 小时 2.5 倍；Gemini 隐式缓存免费；DeepSeek / 智谱 / 月之暗面按输入原价。
- Claude 的 1.25 倍 / 2 倍在代码里按模型名自动套用（`usage/services.py` 的 `rate_for_cache_write`），表里留 0 也不会算错。
- `gemini-4-argon` / `gemini-4-carbon` 当前是限时促销价（$2 / $10），2026-12-01 起回到 $4 / $20，届时需要重跑一次命令。
- 表里同时保留了 `gpt-6-astra`、`gemini-4-neon` 等仍在内核模型列表中的型号，新上架的模型改一行 `MARKET_PRICES` 即可。

价格改了以后，历史行的 `estimated_cost` 仍是旧价。要按新价重算：

```bash
/srv/pioneer-portal/.venv/bin/python manage.py recalculate_usage_costs --dry-run          # 先看差多少
/srv/pioneer-portal/.venv/bin/python manage.py recalculate_usage_costs                    # 全部重算
/srv/pioneer-portal/.venv/bin/python manage.py recalculate_usage_costs --days 30          # 只重算最近 30 天
```

命令按 `raw_payload.token_breakdown` 逐行重算（分批 bulk_update，不会出现逐行查询把磁盘打满的情况），随后如果还要更新看板的预聚合，再跑 `rebuild_daily_stats --days 90`（它只取需要的几个小列，不读 `raw_payload`，可以放心重跑）。

计费口径（`usage/services.py` 的 `calculate_estimated_cost`）：

| 概念 | 取数位置 |
| --- | --- |
| 未命中缓存的输入 | `token_breakdown.input.uncached_tokens` |
| 缓存命中 | `token_breakdown.input.cache_read_tokens` |
| 缓存写入 | `token_breakdown.input.cache_write_tokens`，按 `cache_details.by_ttl` 拆 5m / 1h |
| 输出 | `token_breakdown.output.total_tokens` |

不能用 `prompt_tokens - cached_tokens`：`cached_tokens` 这一列对 Anthropic 是“缓存读 + 缓存写”的混合值，而且 Claude 的 `prompt_tokens` 本身只算未命中部分，相减会把新输入全部算成 0。现在只对没有 `token_breakdown` 的老行才退回这个算法。

### 15.5 面板趋势图为什么读列

「模型用量趋势」原先每张图都要在 SQL 里展开 `raw_payload` 的 JSONB 路径（4 条缓存路径 + 9 条思考路径），走不了索引，一个月区间要 26 秒，正好撞上前端 30 秒的模块超时，页面上就变成“此模块暂时无法加载”。

现在趋势图直接聚合 `cached_tokens` / `reasoning_tokens` 两个整数列，一条 GROUP BY（0.24 秒），不再碰 `raw_payload`。代价是列值必须和 payload 一致，所以：

- 队列导入、keeper 导入、CSV/JSONL 上传三条路径都会写这两列（上传路径本版补上）。
- 有疑问时跑一次审计，它会按模型对比列值与 payload：

```bash
/srv/pioneer-portal/.venv/bin/python manage.py audit_token_columns           # 全表
/srv/pioneer-portal/.venv/bin/python manage.py audit_token_columns --days 30 # 只看最近 30 天
```

全部一致会打印“全部一致：trend 直接读列是安全的”；不一致会列出哪个模型的哪一列差多少，说明有导入路径没写列，需要补写或重新导入。

### 15.6 上线注意

本版没有数据库迁移，网关会自动切换并重启服务。发布脚本在本机是 `ALLOW_AUTO_MIGRATE=1`，有待执行的迁移时会自动备份再迁移；换成 `0` 的环境才需要手工执行：

```bash
/srv/pioneer-portal/.venv/bin/python manage.py migrate
```
