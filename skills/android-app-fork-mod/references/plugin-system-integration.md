# 给开源 App 加插件中心（GitHub 地址安装 / 第三方插件生态）

适用于「输入一个 GitHub 仓库地址，App 自己把它装成插件」这类需求，以及「支持 XX 插件生态」的移植。以 OpenMinis + DSH(Cordis) 实测为准，但判型/安装/降级三层是通用的。

## 1. 输入只有三种形态，先判型再落盘

| 形态 | 判据 | 处理 |
|---|---|---|
| 技能包 / 单技能 | 任意层级存在 `SKILL.md` | 每个 `SKILL.md` 的父目录 = 一个技能，整目录拷进宿主技能区 |
| npm 风格插件（Cordis/DSH 族） | `package.json` + `cordis.patch.yml` + `lib/*.js` | 只做声明式移植，JS 面显式报「不支持」 |
| 未知 | 三者都没有 | 拒绝安装并提示「地址可能指向市场列表页而不是插件仓库」 |

一个包常常同时命中多条（bundle + client + preset + skills）：`kind` 只记主形态，能力列表要全收，不要单选。

## 2. 安装走 codeload zip，不走 contents API

```
URL 解析（github.com/<o>/<r>[/tree/<branch>]）
  → https://codeload.github.com/<o>/<r>/zip/HEAD   （或 /zip/<branch>）
  → 解到 staging → 单根目录解包 → 判型 → 移到 plugins/<id>/
```

理由：不需要 token、不吃 60 次/小时配额、一次拿全树、和用户点「Download ZIP」看到的一致。contents API 递归拉文件在几百文件的仓库上既慢又会限流。

解包防护（三件缺一不可）：条目名含 `..` 或绝对路径跳过；`canonicalPath` 前缀校验；条目数与总字节上限（例如 4 万条 / 128MB）。

## 3. 含 JS 的插件：只移植声明式部分，并**显式列出做不到的**

能移植（进 system prompt 或技能库）：

- `cordis.patch.yml` 的 `personaPrefix` / `personaSuffix` / `postPrompt`（含 `|`、`>` block scalar；inline 值也可能带引号）
- 包内 `skills/`：两种形态都要吃——`<name>/SKILL.md`（原生）和 `skills/<group>/<name>.md`（DSH 扁平片段）
- 包内 `presets/<x>/agent.cordis.yml` 的 persona `prefix`（可选启用，不要默认注入）

做不到（必须写进插件详情的「本版不支持」）：`lib/*.js` 的工具注册、waterfall 拦截、子进程、SQLite 服务、`dshGo` 面板渲染、`client.js` 前端 UI。没有 Node 宿主就是没有，不要在 UI 上装作装好了。

解析纪律：`!!js <expr>` 永不求值（返回原文都算执行面）；`disabled: true` 所在行跳过（往上找 8 行看有没有 `disabled: true` 即可，不用写完整 YAML 解析器，只需要 block-scalar 提取器）；文本进 prompt 前封顶（persona/postPrompt 各 8KiB、单技能 256KiB、技能数 200）。

## 4. 技能落盘要跟宿主扫描器对齐

- 宿主只认 `skills/<id>/SKILL.md` 一级目录时，多级包要按「父目录名」扁平化；**先断言父目录名全局唯一**，重名就加前缀改名并记录。
- 卸载不能用名字猜：导入时在每个技能目录写一个 `.plugin-id` 标记文件，卸载只删标记匹配的目录，绝不动用户自己写的技能。
- 导入/卸载后调用宿主的 reload/rescan（`reloadFromDisk()` 之类），否则要重启才可见。

## 5. 提示词注入点

在 `buildSystemPrompt` 的**静态头**里插（identity 之后、动态 Runtime context 之前），并且只在安装/启用/换预设时重算一次。每次请求都拼时间戳或随机内容会毁掉 OpenAI/DeepSeek 的前缀缓存。

## 6. 交付自检

1. APK/产物里 assets 的 sha256 与磁盘源文件一致；
2. 按**宿主真实的解压规则**模拟一遍（先建前缀映射再重定位，别只数 `SKILL.md`），同时报技能数与文件数；
3. 插件详情页对每个装上去的包都能说清「哪些生效、哪些需要 JS」——这条是能不能宣称「支持某插件生态」的唯一判据。
