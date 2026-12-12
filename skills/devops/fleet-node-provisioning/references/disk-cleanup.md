# 机群磁盘清理（保留/删除决策表）

风哥说「SSD 占用太大，清一下」时按这套走。核心判断不是「哪个目录大」，是「删了会不会废掉运行时、会不会丢产物」。

## 一、审计（三台并行，一轮拿全）

```bash
# 第一步：容量概览 + 根目录一层
df -h / | tail -1
for h in deputy1 deputy2; do echo "### $h"; ssh -o ConnectTimeout=8 $h 'df -h / | tail -1'; done

# 第二步：逐层下钻，只看 >100M 的项
du -h -d1 -x / 2>/dev/null | sort -rh | head -20
du -h -d1 -x /root /var /opt 2>/dev/null | sort -rh | head -20
du -h -d1 -x /root/.hermes /root/.hermes/cache /var/lib 2>/dev/null | sort -rh | head -20
```

`-x` 不能省，否则会跨挂载点统计。远端一次 ssh 里跑完整条链，别为每个目录开一次连接。

## 二、保留清单（误删即事故）

| 路径 | 典型大小 | 为什么不能删 |
|---|---|---|
| `~/.hermes/tools/` | 1.6G | 工具链运行时：ffmpeg / chromium / python / node / cua-driver / uv / ripgrep / agent-browser。删了 browser、vision、voice 全废 |
| `~/.hermes/installs/<hash>/` | 673M | **Python venv**（`environments/` + `test-environment/`），名字像缓存，实际是运行环境 |
| `/var/lib/docker/volumes/<proj>_pgdata` | 70M | ARTEX 的任务与 findings 在 PG volume 里，删了历史全丢 |
| `~/apks/`、`hsks/OUTPUT`、`bundle_out`、`hook_res`、`GPT_HANDOFF` | — | 交付物与逆向结论 |
| `~/.hermes/cache/scratch/<活跃项目>/` | 179M+ | 当前工作树。先对照 memory 里记的工作树路径再动 |
| `~/HermesYF`、`~/work/flclash-*`、`~/work/neko-*` | 1.2G / 300M | 运行代码 + git 仓库 |

## 三、删除清单（按收益排序）

1. **编译缓存**：`~/.cache/go-build`、`~/go/pkg/mod`、`~/.hermes/cache/scratch/go-build*` —— 散落的临时构建目录常几十个，`go clean -cache` 或直接 `rm -rf`
2. **重复的 Android SDK**：`work/sdk`（system-images 3.9G + emulator）与 `/opt/android-sdk` 并存时删 work 那份；`work/build-tools` 同理
3. **`/opt/android-sdk/ndk`** 1.7G —— NDK 只用于编译，跑不了 Gradle 的机器上纯占地方。保留 `platforms/ build-tools/ cmdline-tools/`，adb / aapt 逆向够用
4. **docker 镜像**（`docker rmi`）—— 容器 0 个就删，下次 `docker compose pull` 重拉。同名镜像每台占 2.5G，三台都删收益最大
5. **redroid 镜像** 2.18G —— 按角色：做 APK 动态分析的机器留，纯总管 / 纯执行节点删（连同 `~/redroid-data`）
6. **重复二进制副本**：work 根目录下多份 frida-server（各 100M+）、`jadx.zip` 与 `jadx/` 并存、`stage4-disasm.txt` 这类分析输出
7. **包管理器与浏览器缓存**：`~/.gradle/wrapper/dists`、`~/.cache/pip`、`~/.hermes/cache/uv`（375M）、Chrome / DrissionPage 临时 profile（`dp_*`、`chromium_chrome_url_fetcher_*`，单个几十到 100MB+）、`apt-get clean`
8. **已完成项目的中间产物**：`sel0x/`、unsigned APK、`*.zip` 打包副本、旧 `skills.old.*` / `backup_*`
9. **日志**：`journalctl --vacuum-size=50M`

## 四、角色差异

- **总管**：不跑 APK → redroid 镜像 + `~/redroid-data` 可删；ARTEX 镜像保留（有 paused 任务要 resume）
- **逆向 / APK 机**：redroid 保留，Android SDK 留 build-tools
- **纯执行节点**：上面全部可删

## 五、交付

清理后必须给三样，缺一样风哥会追问：

1. 三台回读 `df -h /`：「原 X% → 现 Y%，省 ZG」
2. **删了什么导致下次要重拉**（如 artex 镜像要 `cd <repo> && docker compose pull`），技术后果照实说
3. 「还能再压的」选项列表，等风哥定 —— 交付物和已发布版本的构建产物不自己决定删

## 实测基线（59G / 59G / 40G 三台）

deputy1 32G → 19G（hsks/work/sdk 3.9G + go-build 3.4G + ndk 1.7G + artex 镜像 2.5G 是大头）；总管 22G → 19G；deputy2 14G → 13G。合计 17G。
