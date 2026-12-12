---
name: mobile-agent-sandbox-audit
description: Use when 判断手机 AI Agent App 有没有沙盒、边界在哪。
version: 1.0.0
author: 御风
license: MIT
metadata:
  hermes:
    tags: [mobile, android, sandbox, isolation, ai-agent, source-audit]
    related_skills: [android-app-fork-mod, offensive-mobile, source-audit]
---

# 手机 AI Agent 沙盒/隔离模型审计

## When to Use

- 风哥问「这个 App 有没有沙盒 / 跟 OpenMinis 一样吗」→ 直接进五层核对。
- 要对某个手机 AI Agent / 编码助手 / 远程控制类 App 做安全评估，先定隔离边界。
- 二改或魔改前要知道哪些能力在隔离层外（无障碍、Shizuku、审批闸）。

回答这类问题的正确姿势：不看宣传语，按启动 argv 和引擎源码分层核对。
一句话定性 → 与对照 App 的差异 → 真正的越界口子在哪。不要写方法论铺垫。

## 第一步：扒源码，不碰 APK

```bash
# 1) 目录树（python 过滤，别管道给 head —— BrokenPipeError 会打断）
curl -s "https://api.github.com/repos/<owner>/<repo>/git/trees/HEAD?recursive=1" | python3 -c "
import json,sys
d=json.load(sys.stdin); t=d.get('tree') or []
print(len(t))
for x in t:
    if x['type']=='blob': print(x['size'], x['path'])"

# 2) 全仓 tarball，分支名不确定就 main 失败再 HEAD
curl -sL -o repo.tar.gz "https://codeload.github.com/<owner>/<repo>/tar.gz/refs/heads/main" \
  || curl -sL -o repo.tar.gz "https://codeload.github.com/<owner>/<repo>/tar.gz/HEAD"

# 3) 稀疏解包，只取要看的目录（Flutter/Android 仓 tarball 常几百 MB，全解能吃满盘）
tar xzf repo.tar.gz --wildcards '*/runtime/*' '*/app/lib/*' \
  '*/app/android/app/src/main/*' '*/docs/*' '*/app/android/app/build.gradle.kts'
```

APK 只在源码混淆/闭源时再下，规则检查用不上二进制。

## 第二步：五层核对（缺一层结论就会错）

1. **rootfs 运行时** — 谁在提供 Linux：`libproot.so` / `libtawcroot.so` / iSH / bwrap / chroot。
   grep：`--rootfs|--link2symlink|--sysvipc|proot|iSH`。看清默认启动器、加速层、失败回退链。
2. **binds** — 宿主哪些路径进了 guest：grep `"-b"|--bind|/sdcard|/storage`。
   `/sdcard`、`/storage` 一进就是隐私面（相册、Download、微信/QQ 落盘文件）。
3. **Android 侧权限** — `targetSdk`、`requestLegacyExternalStorage`、`MANAGE_EXTERNAL_STORAGE`。
   targetSdk<30 + legacy + 存储授权 = 沙盒内可读写整块共享存储。
4. **引擎工具沙箱** — 权限档位（`read-only` / `workspace-write` / `danger-full-access`）、`*-sandbox` 包、审批卡。
   grep `no sandbox backend is usable`、`is not a sandbox`、`不是沙箱`、`approval`。
   关键判断：**包存在 ≠ 手机上可用**。依赖 bwrap/seatbelt 的后端在 Android（user namespace 被禁）起不来，
   此时流程是——默认档下第一次 bash 被拒 → 模型自动带 `danger-full-access` 重试 → 弹审批 → 「本对话都允许」= 永久放行。
5. **沙盒外通道** — 无障碍 / Shizuku / 自连 ADB 的 `android_shell`、免确认、解除限制、远程主机模式。
   这些是设计上就不隔离的；官方文档若自己写「它不是沙箱」，照抄这个定性，别替它圆。

## 交付口径

- 第一行给结论：同上 / 更强 / 没有 / 只有工具级策略不是隔离。
- 差异用 bullets 对照参照 App（运行时、rootfs 发行版、绑定路径、引擎策略、沙盒外通道）。
- 收尾点出真正的口子在哪，并给技术后果（能读写什么、谁在审批、关掉某层会回退到什么）。
- 引用证据给文件路径 + 关键注释原话，不堆行号。

## 坑

- **PRoot 不是容器**：同 App uid，ptrace 改路径，可见面完全由 bind 决定；说「沙盒」时要限定成「用户态路径隔离」。
- **自研加速层是新增攻击面**：第三方 fork + 两三个补丁（如 `wmww/tawc`）比主线 proot 打磨少；
  查 `source.json` 的 repo/commit/patches，并确认能不能在设置里关掉回退。
- **README 与文档会打架**：首页说 sandbox，`docs/guide/*/phone-control.md` 可能写「它不是沙箱」。分层报告，别二选一。
- **别用「有 sandbox 字样」当结论**：`sandboxed webview`（岛屿/第三方页面渲染）跟代码执行沙盒是两回事。
- 已知案例对照：`references/known-agent-apps.md`。
