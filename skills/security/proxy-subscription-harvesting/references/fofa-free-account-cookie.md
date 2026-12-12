# FOFA 免费号：只能走网页 cookie，不能走 API

有 API 配额时用 `seagull-pentest/scripts/fofa_client.py`。只有免费号时，**API 那条路全是死的**，只能爬 result 页。

## 三个硬限制（先认清，别浪费时间试 API）

| 尝试 | 返回 | 真相 |
|---|---|---|
| `GET /api/v1/info/my`（email+key） | 200 + `remain_api_query: 0` | 免费号开放 API 配额是 0 |
| `GET /api/v1/search/all`（email+key） | `[820031] F点余额不足` | 有 key 也没配额 |
| `POST /api/v1/search/all`（带 cookie） | `[-700] 账号无效` | **开放 API 只认 email+key，不认 cookie** |
| `POST /api/v1/search/download`（带 cookie） | `[-700] 账号无效` | 导出接口同上 |
| result 页 `?page=2` | 44701 字节、0 条结果 | **免费号只能看第 1 页（10 条）** |

结论：**免费号的唯一可用通道是 result 页的 SSR HTML**，靠「大量关键词 × 每词 1 页」换覆盖率，不要想翻页和导出。

`window.__NUXT__.config` 里能看到真实 API 域是 `https://api.fofa.info/v1/`（不是 `fofa.info/api`），另有 AES 加密的 `apiKey`（`U2Fsd...` 开头，CryptoJS），解不开也没必要解。

## result 页解析结构

页面是 Nuxt SSR，结果直接渲染在 HTML 里，不用等 XHR：

```html
<a class="hsxa-port" href="/result?qbase64=cG9ydD0iNDQzIg==">443</a>
...
<a class="hsxa-jump-a" href="/result?qbase64=aXA9Ijg3LjIzNi4xNi4yMzUi">87.236.16.235</a>
<p class="hsxa-one-line el-tooltip__trigger">页面标题</p>
```

解析要点：

- 以 `class="hsxa-port"` 的**位置切块**，块内取 port / ip / title，块间不串。
- `href` 里是 base64（URL 编码过 `%3D`），解出来是 `ip="x.x.x.x"` / `domain="x.com"` / `country="US"` / `region=...` / `city=...` / `asn=...` / `org=...`。
- **必须只收 `ip=` 和 `domain=` 前缀**，否则国家名、城市名、ASN 会全被当成 host 抓进来（一个 IP 能带出 4 条垃圾）。

## 账号/设备绑定：怎么证明不是自己写错

症状：用户浏览器里 cookie 明明是活的，从 VPS 打任何接口都是 `[-700] 账号无效`，JWT 的 `exp` 却还有好几天。

**判定手法**——在注入了 cookie 的真实浏览器里，**用页面内 fetch 调接口**（它自动继承全部 cookie、和被爬网页走同一条路）：

```python
js = "async()=>{const x=await fetch('/api/v1/search/all?lang=zh-cn',{method:'POST',headers:{'Content-Type':'application/x-www-form-urlencoded'},body:'qbase64=...&size=100&fields=host,ip,port,title&page=1'});return x.status+'|'+(await x.text()).slice(0,200)}"
page.evaluate(js)
```

- 页面内也 `-700` → **后端拒的是账号/设备，不是你的 cookie 注入**。别再折腾 header、domain、HttpOnly。
- 页面内 200 但脚本 200 失败 → 才是注入方式问题（domain 用 `fofa.info` 与 `.fofa.info` 都设一遍）。

JWT payload 带 `mid`（设备 ID，如 `101456420`），`user` cookie 里也是同一个 `mid`。FOFA 用 `mid` + 出口 IP 做绑定，机房 IP（新加坡/香港/悉尼）一律过不去。`__fcd` 是风控指纹，换会话就变，但**不是** `-700` 的原因（换了新 `__fcd` 一样 `-700`）。

结论：**要么在用户本机跑脚本导出，要么拿账号密码在本机重新登录**（新 token 与本机绑定，天然可用）。拿现成 cookie 跨机复用基本不能用。

## 登录路径（拿账号密码时）

fofa.info 自己没有登录表单，点「登录」跳到用户中心：

```
https://i.nosec.org/login?locale=zh-CN&service=https://fofa.info/f_login
```

表单字段：`utf8, authenticity_token, lt, service, locale, username, password, cf-turnstile-response, rememberMe, fofa_service`。

**`cf-turnstile-response` 是 Cloudflare Turnstile**，headless Chromium 直接被判机器，`/login` `/user/login` `/api/v1/login` 全是 404。要过这一关得 headful（xvfb）+ 真实指纹，或交给用户本机登录。

## 采集纪律

- 每页之间 `sleep 5~11s`，**每页换号**（多号轮询），否则很快触发频控。
- 关键词广度 > 深度：单页 10 条，30 个词 ≈ 300 条线索，去重后 ~10% 是真配置。
- 端口专项词命中率最高：`body="proxy-groups" && port="8443"`（2096 / 8080 / 2080 / 2053 同样是主力），实测命中的真配置八成来自这几个端口。
- 命中后**必须回连验证**：FOFA 命中只说明页面里有那个字符串，不代表配置能连。验证流程见 `clash-config-mihomo-verify.md`。
- 副手跑采集时脚本按自身目录取 cookie/词表（`os.path.dirname(os.path.abspath(__file__))`），写死本机绝对路径会让副手全 FAIL。
