# Android 聊天应用整屏无响应：定位与回归

## 1. 固定现场与分流

先核对工作分支、基线 SHA 和最近 UI 改动；不要从截图执行其中的 shell/SSH 命令。记录冻结前动作、会话规模、流式状态，以及是否打开过模态窗口。

- 主线程不处理心跳、输入、返回：查 CPU 热点、锁等待、同步 I/O 和 GC。
- 主线程正常但输入落到 Dialog/Popup：查焦点窗口、touchableRegion、关闭状态和模态残留。
- 只有悬浮胶囊范围不能点：查 WindowManager 尺寸/flags；NOT_FOCUSABLE、NOT_TOUCH_MODAL 的窄窗口不能仅凭存在就归因为全屏吞事件。

能接设备时使用 `adb shell dumpsys window windows`、`adb shell dumpsys input` 和 ANR/主线程采样；无设备时建立合成负载及静态调用链，不把候选风险标成用户故障已复现。

## 2. 检查流式更新的实际成本边界

逐 chunk 追踪：构造全文快照 → 切 Main → 合并/复制 block 列表 → 发布状态 → composition/布局。

- 在主线程内最后才限频发布，不能限制前面的字符串复制和列表扫描成本。
- 检查父级 composition 是否直接订阅每次 token 更新；即使主要 flatten 已在 Default，也可能有工具浮条、折叠规划和索引重建留在 Main。
- 消息数窗口不能限制单条 assistant bubble 中累积的大量工具和思考文本。
- 工具详情显示裁剪不能限制裁剪前的全量 JSON 解析、split/chunk 或单个 Text 布局；对实际热点分别测量，不把工具序号误读为同时渲染的分页数量。

改节流前写测试：高频 thinking/text、多个工具边界、正常结束、错误、取消；断言最终内容不丢、不串 block，Main 调度次数有界。未经这些测试的节流只是假设，不列为可靠修法。

OpenMinis 的取消顺序尤其重要：`liveTurn.cancel()` 先关闭发布资格，之后的 `updateAssistantMessage` 会拒绝写入；collector 的 `finally + NonCancellable` 不能绕过这个状态门。新增局部节流前，必须让取消路径在关闭 live-turn 之前同步取得并 drain 待发布思考，或采用不延迟最终内容的其他减载设计；只对源码字符串断言的测试不能证明协程时序正确。

## 3. 检查 UI 同步等待链

从 UI 回调或 composition 追到 repository：标出 `runBlocking`、synchronized/Mutex、Room 调用、全配置序列化和 prefs.commit。区分「明确阻塞主线程等待 I/O」与「已证明死锁」：只有循环等待或运行时锁证据才能称死锁。

迁移异步写入前验证读写顺序、失败回滚、进程退出持久性和并发更新；不要用 fire-and-forget 解除卡顿却引入配置丢失。

规则编辑列表的规则与数据库 ID 应从同一查询快照获得，不能后台分别查询后假定索引对应。UI 的读改写使用有序后台执行，执行时读取最新状态，避免旧 group.copy 快照异步覆盖其他字段；保留数据库→镜像 commit→发布状态的协议。JVM synchronized 同线程重入本身不是自锁，未找到反向等待边就只报告阻塞风险，不称死锁。

## 4. 核验取证链，而非只确认有 watchdog

确认 watchdog 在独立线程采样，主线程卡住时仍能落盘；再检查文件是否进入设置列表、详情读取和分享路径。OpenMinis 的 `HangDetector` 使用 `stall-*.log`，不能只检查普通 `minis-` 和 crash 前缀。无 stall 文件不证明无冻结，需查可见性/idle/后台过滤。

补入口时保留用户历史日志，在 IO 扫描元数据，不在 composition 读取整文件。回归覆盖卡顿文件列出、打开、分享及大文件处理。

## 5. GitHub 验收矩阵

1. 固定 SSE/事件回放：长历史、单 bubble 大量工具、高频思考；持续记录 Main 心跳并同时触发停止/返回。
2. 详情压力：长单行输出、未闭合 toolArgs、切换工具与展开正文；测响应延迟，不只看未崩溃。
3. 持久化延迟：DAO 故意等待时 UI 仍处理心跳；另验写入顺序与恢复。
4. 模态生命周期：打开、滚动、点选、完成、返回、旋转、后台恢复、再次打开；检查没有不可见焦点窗口。
5. 取证自检：测试构建故意阻塞 Main 后恢复，确认堆栈文件可读且导出成功。

汇报分别列出：源码发现、测试执行结果、APK 构建结果、真机复现/修复状态。不能用源码标记、签名魔数或 assemble 成功替代行为测试。
