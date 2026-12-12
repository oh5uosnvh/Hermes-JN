# 中国大陆三大运营商可达性测试（tcptest.cn API）

用途：节点端到端验活通过后，还要回答「这节点在国内通不通、三大运营商各多少延迟」。这是第三层验证——TCP 通、端到端出网通，都不代表国内用户连得上。

**用 tcptest.cn，不要用 itdog.cn。** itdog.cn 挂 Cloudflare 全屏盾，需要住宅出口 + headful 浏览器；tcptest.cn 的 API 完全无盾，`requests` 直打即可，全程不需要浏览器。

## 接口

```
GET  https://www.tcptest.cn/api/v1/nodes?after=0&limit=500
POST https://www.tcptest.cn/api/v2/tasks          {"type":"ping","target":"<ip>","ip_family":"ipv4"}
GET  https://www.tcptest.cn/api/v2/tasks/{id}            进度
GET  https://www.tcptest.cn/api/v2/tasks/{id}/results    结果
```

请求头带 `User-Agent`（浏览器串）+ `Referer: https://www.tcptest.cn/ping/`。

### nodes（节点清单，只取一次）

177 个探测节点，字段里关键的是 `operator`（`电信` / `联通` / `移动` / `海外`）和 `region`、`display_location`、`enabled`。建 `uuid -> operator` 映射，后面按运营商归类全靠它。

### tasks（创建任务）

返回 **HTTP 202**，body 形如：
```json
{"id":"<task-id>","expected_results":177,"received_results":0,"cost_units":177,"state":"created"}
```

### results（拉结果）

`{"results":[{"node_uuid":"...","success":true,"latency_ms":2.079,
"data":{"ip_location":"美国/加利福尼亚","asn_organization":"JINX CO., LIMITED"}}]}`

## 致命坑

- **创建返回 202 不是 200。** 用 `if status_code != 200: return error` 会让每一个 IP 都显示 `HTTP 202` 失败，整批 43 个 IP 全灭，看起来像「站点不可用」。接受 `200/201/202`。
- **轮询判定用 `received_results >= expected_results`**，不要用「结果数两次采样没变」。卡住的任务和完成的任务在计数上看起来一样，会提前返回半截数据。
- **实际返回行数常少于 `expected_results`**（177 个节点只回来约 100 条，部分节点不上报）。通过率按 `ok / len(results)` 算，别拿 177 当分母，否则正常节点被误判成「60% 可用」。
- **并发 4 就够**，单任务约 10 秒。并发再高容易触发限流。

## 输出形态（风哥要的样子）

每个 IP 一行：`IP  通/总  超时数 | 电信avg 联通avg 移动avg  判定`，按三网均值升序排，另存一份 CSV（列：ip / ok / total / timeout / 电信ms / 联通ms / 移动ms / 海外ms / 三网均值）。判定阈值：≥80% 通 `★可用`，≥50% `△勉强`，否则 `✗不可用`。

## 解读规则

- **同 /24 内差异可以极大**：同段一个 IP 电信 350ms、隔壁 80ms。必须逐 IP 测，绝不能按网段推断。
- 电信通常最差（多数 250-350ms），移动通常最好（80-200ms），联通居中。给出「三网通用 / 电信向 / 联通向 / 移动向」四组推荐，比一个总榜有用。
- 通率低于 50% 的 IP 直接从可用清单剔除，别当成「延迟高」留着。

## 参考实现

`scripts/tcptest_china_isp.py` — 加载 nodes → 并发建任务 → 轮询 → 按运营商汇总 → 输出表格 + `ip_cn_latency.csv` + `ip_cn_ok.txt`。

用法：`python3 tcptest_china_isp.py ip_list.txt`
