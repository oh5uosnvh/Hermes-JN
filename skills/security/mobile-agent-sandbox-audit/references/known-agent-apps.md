# 已知手机 Agent App 的沙盒栈

按层记录，便于下次直接对照，不必重新扒一遍。新增案例照这个形状追加。

## OpenMinis（OpenMinis/OpenMinis）

- 运行时：Android 用自家 fork 的 proot（`OpenMinis/proot`）；iOS 用 iSH（x86 模拟）。
- rootfs：Alpine minirootfs，`deps/build_proot.sh` + `scripts/prepare_android_sandbox.sh`。
- 定位：README 明写「a sandboxed Alpine Linux environment runs on-device」。
- 口子：native offload 的活交给平台原生代码，不经过沙盒。

## dsh-Go（ccch1mneyyy/dsh-Go，DeepSeek 官方 CLI 引擎的手机壳）

- 运行时：Android `libproot.so --rootfs=<私有目录> --link2symlink --sysvipc -L -0`；默认叠加 `libtawcroot.so`
  （= `wmww/tawc` commit a49a407 + `bind-aware-oracle.diff`、`shm-bind-precedence.diff`，见 `runtime/tawcroot/source.json`）。
  启动链：tawcroot → PRoot → direct（开发者选项里的直接启动），逐级回退。
- rootfs：Ubuntu + Node，引擎 `@deepseek-ai/dsh`（0.2.x）；能 apt 装包。
- iOS：iSH（`runtime/ios/guest/metadata.mjs` 以 iSH capability 表述）。
- binds：`PhoneStorage.binds()` = `<externalStorage>:/sdcard` + `/storage`，仅在用户授权存储且宿主可读时挂。
  `targetSdk=28` + `requestLegacyExternalStorage="true"` → 授权后整块共享存储可读写。
- 工具级策略：`read-only` / `workspace-write` / `danger-full-access` + `@deepseek-ai/dsh-bash-sandbox` / `dsh-fs-sandbox`。
  手机本机没有可用后端：注释原文「本机没有 bash 沙箱，审批是最后一道闸」；首次 bash 返回 `no sandbox backend is usable`，
  UI 显示成中性的「需要授权」而非报错，随后模型带 danger-full-access 重试触发审批卡。
- 沙盒外通道：`android_shell`（无障碍 / Shizuku / 自连 ADB，逐条原生确认；「本轮允许」「始终免确认」「解除限制」可放行）。
  官方文档原话：「它不是沙箱；shell 身份不等于 root」。
- 另有「远程主机」模式：命令在用户电脑上跑，不经手机沙盒。

## 对照结论模板

「跑代码/装包」维度两者同级（都是 PRoot 用户态，dsh-Go 的 rootfs 更完整）；
但 dsh-Go 多两处：授权后挂整块共享存储、无障碍/Shizuku 的沙盒外 shell。
防 AI 越界要盯「手机操控 + 沙盒外重试 + 解除限制」，不是 Linux 环境本身。
