# 若依管理系统（RuoYi-Vue）接口测试用例

> **版本**：V1.0 | **日期**：2026-12-07 | **测试人**：小杨 | **被测版本**：RuoYi-Vue v3.9.2
> **工具**：Postman（Collection + Test Script 断言） | **集合**：`若依管理系统.postman_collection.json`

---

## 1. 测试说明

### 1.1 覆盖范围

围绕功能测试的 3 个核心模块，选取 10 个关键接口做接口层验证，重点补手工界面测不出来的东西：

| 目标 | 说明 |
|------|------|
| 接口契约 | 请求参数能否被正确解析，响应结构是否符合约定（`code` / `msg` / `data` / `rows` / `total`） |
| 鉴权 | 不带 Token 时是否被拦截 |
| 数据流 | 新增 → 查询 → 修改 → 删除 的链路是否闭环 |
| 异常容错 | 传入不存在的 ID 时后端如何响应（**此处在 BUG-002 中暴露问题**） |

### 1.2 关键约定：断言要看 `body.code`，不是 HTTP 状态码

若依通过统一响应封装返回业务结果，认证失败处理类里显式写了 `response.setStatus(200)`：

```java
// AuthenticationEntryPointImpl
ServletUtils.renderString(response, JSON.toJSONString(AjaxResult.error(401, msg)));
// ServletUtils.renderString 内部：response.setStatus(200);
```

所以**无论成功、未授权还是后端异常，HTTP 状态码都是 200**，真正的结果在响应体 `code` 字段：

| 场景 | HTTP 状态码 | 响应体 code |
|------|------------|-------------|
| 正常 | 200 | 200 |
| 未登录 / Token 失效 | 200 | 401 |
| 后端未捕获异常 | 200 | 500 |

> 这也是为什么只断言 `pm.response.to.have.status(200)` 是无效测试——它永远通过。必须断言 `body.code`。

### 1.3 用例之间是有依赖的

```
获取验证码 → 登录 → 取到 token
                      ↓
                  新增用户 → 查询（取 userId）→ 修改用户 → 删除用户
                  新增角色 → 查询角色
                  未授权验证 / 异常输入验证
```

新增用户接口不返回 `userId`，所以新增之后要再查一次列表把 id 取出来，供修改和删除使用。**这 10 条用例必须按集合顺序执行，不能单独乱序跑。**

---

## 2. 前置准备

1. **启动被测环境**：MySQL、Redis、后端 `:8080`（前端不影响接口测试）
2. **生成验证码并写入环境文件**：

```bash
python utils/get_captcha.py
```

脚本会调用 `/captchaImage` 拿 `uuid`，再从 Redis 读 `captcha_codes:{uuid}` 得到验证码答案，写进 `doc/ruoyi_env.json`。

3. **2 分钟内执行集合**——验证码有效期 2 分钟，且登录成功后立即从 Redis 删除。

> 如果验证码读不出来：确认 Redis 已启动（默认 `localhost:6379`）；端口不同时设置环境变量 `REDIS_HOST` / `REDIS_PORT` / `REDIS_PASSWORD`。
> 也可以在「系统管理 > 参数管理」把 `sys.account.captchaEnabled` 改为 `false`，此时登录不需要验证码，脚本会自动跳过。

---

## 3. 用例清单

| 用例ID | 模块 | 接口 | 方法 | 关键入参 | 前置条件 | 预期结果 | 执行结果 |
|--------|------|------|------|----------|----------|----------|----------|
| API-01 | 登录 | `/captchaImage` | GET | — | 后端已启动 | `code=200`，返回 `uuid` 与 base64 图片；`captchaEnabled` 反映验证码开关 | 待执行 |
| API-02 | 登录 | `/login` | POST | `username` / `password` / `code` / `uuid` | 已执行 API-01 并取得验证码 | `code=200`，返回非空 `token` | 待执行 |
| API-03 | 用户管理 | `/system/user` | POST | 用户名、昵称、密码、`deptId=103`、`roleIds=[2]` | 携带有效 Token | `code=200`，`msg` 含"成功" | 待执行 |
| API-04 | 用户管理 | `/system/user/list` | GET | `pageNum=1`、`pageSize=10`、`userName=新增的用户名` | 已执行 API-03 | `code=200`，返回 `total` / `rows`，能查到刚新增的用户 | 待执行 |
| API-05 | 用户管理 | `/system/user` | PUT | `userId`、改后的昵称、`sex=1` | 已从 API-04 取得 `userId` | `code=200`，修改成功 | 待执行 |
| API-06 | 用户管理 | `/system/user/{userId}` | DELETE | 路径参数 `userId` | 已执行 API-05 | `code=200`，`msg` 含"成功"，用户被删除 | 待执行 |
| API-07 | 角色管理 | `/system/role` | POST | `roleName`、`roleKey`、`roleSort=1`、`menuIds=[1,100,101]` | 携带有效 Token | `code=200`，新增成功 | 待执行 |
| API-08 | 角色管理 | `/system/role/list` | GET | `pageNum=1`、`pageSize=10`、`roleName=新增的角色名` | 已执行 API-07 | `code=200`，`rows` 至少 1 条 | 待执行 |
| API-09 | 异常验证 | `/system/user/list` | GET | — | **不携带 Token** | HTTP 200，`code=401`，`msg` 含"认证失败" | 待执行 |
| API-10 | 异常验证 | `/system/user/999999` | GET | 不存在的 `userId` | 携带有效 Token | 返回友好提示（如"用户不存在"），**不得抛空指针** | 待执行（预期失败，对应 BUG-002） |

---

## 4. 变量与数据流

| 变量 | 来源 | 用途 |
|------|------|------|
| `baseUrl` | 环境文件，默认 `http://localhost:8080` | 所有请求 |
| `username` / `password` | 环境文件，默认 `admin` / `admin123` | 登录 |
| `captchaUuid` / `captchaCode` | `utils/get_captcha.py` 写入 | 登录 |
| `token` | 登录请求的 Test Script：`pm.environment.set('token', body.token)` | 后续所有鉴权请求 |
| `testUserName` / `testNickName` | 新增用户的前置脚本，用时间戳生成唯一值 | 新增、查询、修改 |
| `userId` | 分页查询的 Test Script 从 `rows[0].userId` 取出 | 修改、删除 |
| `roleName` / `roleKey` | 新增角色的前置脚本，用时间戳生成唯一值 | 新增角色、角色查询 |

唯一化处理（时间戳后缀）是为了让集合**可以反复运行**——否则第二次跑就会撞上"用户名已存在""权限字符已存在"的唯一性校验。

---

## 5. 执行方式

### 5.1 Postman GUI

1. 导入 `doc/postman导出/若依管理系统.postman_collection.json`
2. 导入 `doc/ruoyi_env.json`，右上角环境选「RuoYi 本地环境」
3. 先跑 `python utils/get_captcha.py`
4. 选中集合 → Run → 按顺序执行

### 5.2 Postman CLI（推荐）

**不需要登录 Postman 账号。** 本地集合的运行完全离线，CLI 开头那句 `No authorization data found` 只是提示，不影响执行。

```bash
# 1. 生成验证码并写入环境文件
python utils/get_captcha.py

# 2. 运行集合，日志重定向留档
postman collection run "doc/postman导出/若依管理系统.postman_collection.json" \
  -e doc/ruoyi_env.json \
  > reports/接口测试执行记录.txt 2>&1
```

> 注意：`--output` 参数会把运行结果发布到 Postman 云端，**那个才需要登录**，所以这里改用输出重定向。日志里包含每条请求的耗时、每条断言的通过/失败、失败断言的具体原因，作为执行证据足够用。

---

## 6. 结果判定

| 指标 | 数量 |
|------|------|
| 请求数 | 10 |
| 断言数 | 29（验证码开启时） |
| 预期通过 | 28 |
| 预期失败 | 1（API-10，即缺陷 BUG-002） |

**API-10 失败是设计如此。** 这条用例断言的是"应该返回什么"，而系统当前的行为是错的，所以它会失败——这正是接口回归发现缺陷的证据，不是用例写错了。缺陷详情见 [RuoYi-Vue缺陷记录.md](RuoYi-Vue缺陷记录.md)。

---

## 7. 执行记录

| 执行日期 | 环境 | 执行方式 | 通过 / 总数 | 备注 |
|----------|------|----------|-------------|------|
| 2026-12-07 | Win11 + 后端 8080 + MySQL + Redis | Postman CLI v1.83.1 | **28 / 29** | 唯一失败为 API-10，命中缺陷 BUG-002；日志见 `reports/接口测试执行记录-20261207.txt` |
