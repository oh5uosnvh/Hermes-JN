# WHMCS security-only 补丁逆向（以 2021-02-26「文件访问」洞为例）

目的：拿到某次 security-only release 到底改了什么、是不是可利用，而不是被“版本命中”四个字牵着走。

## 步骤

### 1. 直接下补丁 zip —— 它会点名被改的文件
security-only 补丁只打包**被改动**的文件。2021-02-26 那次对 EOL 的 7.7/7.8/7.9 发布的 zip 里就只有一个代码文件 + 一个 .htaccess：
```bash
curl -sL -o patch.zip 'https://www.whmcs.com/download/1505/security_patch_77_78_79_2021-02-26.zip'
unzip -l patch.zip     # → whmcs/vendor/whmcs/whmcs-foundation/lib/File/Storage.php (+ vendor/.htaccess "Deny from all")
```
`whmcs.com/download/<id>/security_patch_*.zip` 常可直连（HTTP 200），不需要后台登录。拿到文件清单 = 漏洞落点，比猜快 10 倍。

### 2. 拿明文逻辑
补丁里的 vendor `.php` 是 **ionCube 编码**，无 decoder 读不了。找 decoded 源码（raw.githubusercontent.com 的 whmcs decoded 仓库），看文件头 `Version:X.Y.Z` 判版本。

### 3. 判 fix 内容 —— nulled 的 “7.10.x decoded” 不可信（最大的坑）
公开的 nulled “7.10.2 decoded” 多数**已经是打过补丁的版本**（≈8.x 去掉错误处理），不能当 pre-patch。可靠判法：拿一个**已知更晚版本**的 decoded（如 8.12.1）跟目标版本逐行 diff——
- 晚版存在、目标版缺失的代码块 = 补丁加的东西；
- **晚版也没有的守卫 = 补丁根本没加它**。
经验法则：若两年后的 8.12.1 的 `Storage.php` 里都没有 `realpath/.. /basename` 守卫，那这个补丁就不是路径穿越修复。

## 2021-02-26 的实测结论
- 单文件 `File/Storage.php`；唯一功能改动 = `createFilesystem()` 里把 `createFilesystemAdapter($subPath)` 包进 `try { } catch (\Exception $e) { throw new StorageException(...); logActivity(':go-1665-storage-settings-troubleshooting'); }`。**无任何路径守卫**；8.12.1 仍无 → 错误处理/fail-closed 修复，**不是任意文件读取**。
- Storage 资产入口：`clientFiles / downloads / emailAttachments / emailTemplateAttachments / projectManagementFiles / ticketAttachments / kbImages / emailImages` → `FileAssetSetting->createFilesystemAdapter($subPath)` → Flysystem Local。其中只有 `projectManagementFiles($projectId)` 传 subPath，且 `(int)` 强转；其余读 sink 的 filename 全来自 DB（`tbldownloads.location` / `tblclientsfiles.filename` / 工单附件列表），`Upload::getCleanName()` 又剥 `/ \` → **没有请求参数能把穿越塞进存储读取**。

## 活体验证点（确认“读不到配置”）
```
GET /configuration.php                              → 200 / 0B（PHP 执行，不吐源码）
GET /vendor/whmcs/whmcs-foundation/lib/File/Storage.php → 200 / 0B（执行）
GET /includes/thumbnail.php                         → 200 / 1×1 空白 GIF（默认占位，非任意读）
GET /includes/api/getticketattachment.php           → Fatal error: Class 'App' not found in /www/wwwroot/whmcs/...(仅泄绝对路径)
GET /modules/addons/project_management/project_management.php → "This file cannot be accessed directly"
```

## 结论模板（写报告用）
「该 CVE/补丁在目标版本未打，但逆向显示其为 <错误处理/守卫XX>，`FROM`/sink 不接受攻击者可控路径，且 `configuration.php` 经 HTTP 不可读（PHP 执行）→ 不构成任意文件读取，非配置/DB 泄露路线」，并用 8.x 对照 + 活体 0B 响应作证据。
