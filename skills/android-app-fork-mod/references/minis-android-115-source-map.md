# Minis(OpenMinis) 安卓 1.15 源码改动地图

开源树只有 1.15；1.16 系列只有 release 二进制。要动 1.16 只能打 APK，退回 1.15 改源码则用本文件。
每次仍按 SKILL.md 第 1 步用 API 复核分支/tag/versionCode，不要凭本文件当存在性证明。

## 基线

```
仓库      https://github.com/OpenMinis/OpenMinis
公开树    main 1a71df0f → versionCode 37, versionName "1.15"
分支      main / v1.10 / v1.12 / v1.13 / v1.14 / v1.15 / android-1.15-tailscale-fix
1.16      MinisApp-1.16-beta.10-build48-arm64-v8a.apk（约 47.2MB），无源码
          tag 0-beta-build48 是 annotated tag，解引用后仍指向 1.15 那个 commit
安卓工程  src/android（全 Kotlin + Compose）
```

共存改法：`applicationId com.openminis.app` → `<原包名>.yf`，versionCode +1，app 名另起，签名自签。
换包名后无障碍组件要写成 `新包名/com.openminis.app.accessibility.MinisAccessibilityService`（保留真实类全名）。

## 一、人格（SoulStore）

`src/android/app/src/main/java/com/openminis/app/agent/SoulStore.kt`（约 649 行）

- `:214` `MEMORY_SUBDIR = "minis-global/memory"` → 正文落 `<filesDir>/minis-global/memory/SOUL.md`
- 格式：YAML frontmatter（`name` / `icon` / `style` / `lang` / `body`）+ markdown 正文
- 长度上限（语言感知）：`:259` `CJK_RATIO_THRESHOLD = 0.3`、`:263` `CHINESE_CHAR_LIMIT = 1600`、`:264` `ENGLISH_WORD_LIMIT = 1000`；CJK 码点占比 >30% 按字符计，否则按词计
- `:270` `fun isOverLimit(body): SoulBodyLimitCheck` ← **唯一裁决函数**，短路成恒 `Ok` 就同时解开下面三个写入面
- 三个写入面（缺一个就还会被拦）：
  1. 设置页 Save 校验
  2. `minis-config` 写入器
  3. `SystemPromptBuilder` 构建期 fallback 裁剪（`:583` 附近）
- 提示词组装除正文外还固定追加：soulEditHint（声明 name/icon/style/lang/body 可改、让模型别声称改不了人格）、`styleBlock()`（把 style 字段渲染成独立段落当硬约束）

单份 → 多人格的最小改法：

1. 新增 `minis-global/personas.json`：`{ "active": "<id>", "items": [ {"id","name","body","icon","style","lang","builtin"} ] }`
2. 首次运行把现有 `SOUL.md` 迁成一条 `builtin=false`，老用户不丢
3. 内置人格从 `assets/soul_personas/<id>.md` 读，读出后算 sha256 与任务书给的哈希比对，不一致就 abort
4. 所有读 body 的地方改成读 `active` 那条；切换/保存后让 `SystemPromptBuilder` 缓存失效，**不要每请求拼时间戳**（会毁掉前缀缓存）
5. 内置条 `builtin=true`：可改可复制不可删

## 二、技能（SkillRepository）

`src/android/app/src/main/java/com/openminis/app/data/repository/SkillRepository.kt`

- `:204` `skillsDir = <filesDir>/minis-global/skills`，布局 `minis-global/skills/<id>/SKILL.md`
- 已有接口：`importFromContent(content, source, sourceURL)`、`importFromGitHub(...)`、`updateFromURL(...)`；元数据进 SQLite（`importSource` / `sourceURL` 列）
- 磁盘扫描 `SkillDiskSignature.skillIdsOnDisk` **只认直接子目录里的 SKILL.md** → 多级技能包必须先按 SKILL.md 父目录建前缀映射再把该目录下所有文件重定位（只搬 SKILL.md 会技能可见、辅助文件全丢）
- 已有 UI：
  - `ui/settings/SkillsManagementScreen.kt` 技能管理页
  - `ui/settings/MinisSkillsBrowserScreen.kt` 官方技能浏览器
  - `ui/settings/SkillSourceUrl.kt` 「复制来源 URL」，只在 `importSource == URL` 且 `sourceURL` 非空时可用

- 整包内置技能（首启 seed）：资产放 `src/android/app/src/main/assets/`，三件一组——`yg_skills.zip`、`skill_manifest.json`（每文件 source→target + sha256 + 重名重映射）、`soul_personas/<id>.md`。首启解到 `minis-global/skills/<id>/` 并逐文件对 manifest 里的 sha256，任一条不符就 abort 报具体条目。marker 里写 **zip 的 sha256**（不是版本号也不是读取时间），哈希一致就跳过 → 升级重装不会重复解、也不会覆盖用户改过的技能。这套打包产物与「走 APK 路线」时用的完全一致，换路线时直接拷进 assets，不要重新打一遍。

加「插件市场 / 从 GitHub 地址装」= 在 `importFromGitHub` 上扩：
`https://codeload.github.com/<o>/<r>/zip/HEAD`（不吃 API 配额）→ 三分类判型（任意层级有 `SKILL.md` = 技能包；`package.json` + `cordis.patch.yml` = Cordis 插件，只做声明式移植；都没有 = 拒绝并提示可能是市场列表页）。解包防护、`.plugin-id` 卸载隔离、做不到的能力明确列「本版不支持」的完整口径见 [plugin-system-integration.md](plugin-system-integration.md)。

## 三、服务商模型列表

- 目录拉取：`provider/ModelsDevApi.kt:94` `fun fetchModels(forBaseURL: String, fresh: Boolean = false): List<LLMModel>`
- 各 provider 自带：`provider/openai/OpenAIModelsApi.kt`、`provider/openai/CodexModelsApi.kt`、`provider/openrouter/OpenRouterModelsApi.kt`、`provider/gemini/GeminiModelsApi.kt`
- UI 入口：`ui/settings/ProviderListScreen.kt`（添加服务商 / 更新模型）、`ui/settings/ModelGroupsScreen.kt`
- 「刷新即替换」：真正的合并点在 `data/repository/ProviderRepository.kt`，不在上面这些 API 层。上游留了 `MODEL_ABSENCE_GRACE_MS`（约 24 小时）宽限期：provider 不再返回的模型只被标成 unavailable、不删，所以「刷新」只增不减，上游删掉的模型还能在列表里躺一天——这就是用户说的「旧的还在」的机制根源，别去 API 层瞎改。
- 改成成功后整表替换为本次 `fetched`，但必须**保留 `isCustom` 条目**：那是用户手填的模型，任何 `/v1/models` 都不会返回它，删掉是丢数据不是刷新。失败语义留在调用方——拉取失败保留原表不清空，只报错。验收贴「拉取前 N → 拉取后 M」，并补一次「上游删掉一个模型再刷新」的实测，光看条数变化证明不了删除生效

## 四、构建

- `src/android/app/build.gradle.kts` 里 `versionCode` / `versionName` 是唯一版本源
- 编译一律 GitHub Actions（本机不装 Android SDK）：`./gradlew assembleRelease`，签名用 CI 里 `keytool` 生成的 keystore 或私库自带；产物只进私库 release，公开 run 的 artifacts 必须 0
