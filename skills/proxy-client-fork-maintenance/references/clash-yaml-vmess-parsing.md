# Clash YAML → sing-box 转换坑（VMess「全挂」类问题）

症状：同一份订阅，Clash 系客户端（FlClash/mihomo）全通，NekoBox 全部节点「不可用」。差异一定在转换链：

```
订阅 YAML → RawUpdater bean → ConfigBuilder JSON → 内核 outbound
```

## 铁律：先拿真实订阅 YAML 再定论
症状对比只能证明「转换层有差异」，具体丢什么字段必须看真实文档。凭症状猜根因会连错（先猜 alterId 空值、再猜 zero 加密，都不是主因）；真实 YAML 一到手当场实锤。让风哥直接把订阅 yaml 发过来，比远程猜快十倍。

## 已实锤的差异清单
1. **老键 + 大写键**：不少机场文档用顶层 `ws-path` / `ws-headers`（Clash 老格式），且 `ws-opts` 里的键首字母大写（`Path`）。转换层只匹配小写 `ws-opts.path` → path 全丢 → ws 握手打到 `/` → 服务端全拒。修法：顶层加 `ws-path`/`ws-headers` 分支，ws-opts 内键统一 `.lowercase()` 比较
2. **ws-opts.headers 只透传 Host**：Host 之外的头（User-Agent / 自定义 token）被丢弃，校验这些头的网关直接拒绝裸握手。修法：bean 存 extraHeaders（Kryo 版本门 +1 保持旧数据兼容），构建时注入 sing-box ws transport headers
3. **security auto+TLS → zero**：sing-box 把 `auto` 改写为 `zero`（明文），mihomo 走 `AutoSecurityType()`（arm64 = aes-128-gcm）；老 v2ray 服务端拒 zero。App 层修法：ConfigBuilder 对 auto/blank + TLS 显式发 `aes-128-gcm`（不动内核；上游 1.14 仍是 zero 行为）
4. **YAML 键大小写混用是普遍坑不限于 ws-opts**：转换层所有 `when (key)` 分支统一对 key 做 `.lowercase()` 再比较，禁止精确小写字面量匹配；YAML 无 schema 强约束，机场文档大小写随意
5. **Clash 老格式顶层别名键（ws-path/ws-headers）与 ws-opts 并存时值相同**：转换层两个分支都写 bean 字段无害，但必须都支持——只支持其一就丢字段

## 协议层一致性验证法
怀疑内核加解密时：把 mihomo 用的 sing-vmess 与 sing-box 用的 sing-vmess 逐文件 diff（先 sed 替换 import 路径再 diff）。AuthID / KDF / chunk 加密一致则排除协议层，锁定转换层——避免在内核里白挖。

## 排查顺序
真实 YAML → RawUpdater 键匹配 → ConfigBuilder 输出 JSON → 内核 outbound 行为（对照上游同版本源码，注意上游的历史行为可能就是「坑」本身）。
