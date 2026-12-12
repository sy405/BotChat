# Android 签名与密钥迁移专项（0.2.0）

## 0. 最终决议（2026-12-12，已执行）

- **新 applicationId：`com.botchat.bot_chat.v2`**（已写入 `client/android/app/build.gradle.kts`；
  Kotlin `namespace` 保持 `com.botchat.bot_chat`，不影响安装身份）。
- **使用全新生产签名密钥**，由维护者在可信环境生成并离线备份；
- **密钥与密码不得进入 Git、交付包、普通文档或 CI 日志**；
- release 构建从 `client/android/key.properties` 读取签名信息（文件被 `.gitignore` 排除）；
  缺失时构建出未签名 APK，**不得作为发布物**；
- 旧版 0.1.0 与新包 applicationId 不同，可并存安装；旧包停止更新。
- **验证状态：本环境未安装 Android SDK/Java，未构建、未真机验证**（见 `VERIFICATION.md`）。

### 维护者生成新密钥（只在可信环境执行，AI 不生成、不接收）

```bash
keytool -genkeypair -v \
  -keystore botchat-release-v2.keystore \
  -alias botchat-v2 \
  -keyalg RSA -keysize 4096 -validity 10000
```

- 密码通过交互式提示输入，不要写进命令、脚本、shell history 或 CI 日志；
- 至少两份离线备份，放在物理/逻辑隔离的位置；
- 把 keystore 的 Base64 放进 CI 受保护 Secret（如 `ANDROID_KEYSTORE_BASE64`），
  密码、alias 分开保存；
- 构建前运行 `python scripts/scan_secrets.py .`，发现 keystore/密码即阻断。

### 旧版迁移说明

1. 0.1.0 用户安装 `com.botchat.bot_chat.v2` 新包后，两个应用**并存**，不会覆盖旧包；
2. 新包需要重新登录（服务端账号不变）；聊天记录在服务器，不会因换包丢失；
3. 旧包不再接收更新；确认新包可正常使用后，再卸载旧包；
4. 旧包本地只保存服务器地址与 token，卸载不会删除服务器数据；
5. 服务端可以继续使用原实例数据库（0.2.0 自动迁移），不需要因 Android 包名改变而迁移数据；
6. 发布公告必须写明：旧签名密钥已泄露、旧包停止更新、新包 applicationId 不同、
   不要安装来源不明的“覆盖升级包”。

> 本文只记录公开信息（证书 Subject、SHA-256 指纹、文件摘要、签名方案），
> 不包含、也不得补充任何 keystore 密码、私钥或密钥库 Base64 内容。

## 1. 现状取证（2026-12-12 复核）

检查对象：0.1.0 完整包中的 `01-Android客户端/BotChat-0.1.0.apk`。
使用只读工具 `scripts/verify_apk.py`（不依赖 apksigner，直接解析 ZIP 与 APK Signing Block）。

| 项目 | 实测结果 |
|---|---|
| APK 大小 | 51,687,677 字节 |
| APK SHA-256 | `91F82FAEF5275F91F209BDC5BD56E9D542FDA371D39A6979907E88442B580D01` |
| 包内校验清单记录 | `0FD69B4B66DF6990BF18A9558581B23D9D9A3B3DA33E4F7D9E11736BF4B5454F` |
| 签名方案 | **仅 v1**（`META-INF/BOTCHAT.RSA` + `.SF` + `MANIFEST.MF`） |
| v2 / v3 APK Signing Block | **未发现**（文件末尾无 `APK Sig Block 42`） |
| 证书 Subject | `C=CN, ST=Chongqing, L=Chongqing, O=Bot Chat, OU=Bot Chat, CN=Bot Chat` |
| 证书 SHA-256 | `1A7441E7827985F62F4810F00D79839847535046582B013D202FAAAEF331496E` |
| 证书有效期 | 2026-12-05 → 2054-04-22 |
| 同包内 `.idsig` | 存在（v4 分离签名），但主体 APK 无 v2/v3 块，二者不能互相证明完整签名链 |
| 同包内 `botchat-release.jks` | 存在（2,253 字节） |
| 安装说明中的 keystore/key 密码 | 明文存在（已从 0.2.0 文档删除） |

### 必须诚实记录的不一致

1. **APK 文件摘要与包内校验清单不一致**：交付包内 APK 不是清单记录的字节流。
2. **签名方案与清单声明不一致**：清单声称 v2+v3，实测只有 v1。
3. **证书指纹与清单一致**：说明重签/替换仍使用了同一把已随包分发的密钥。
4. GitHub Release 页面的 `v0.1.0` 资产当前返回 404，无法与官方资产交叉比对。

因此：**不能宣称这个 APK 是“已验证的官方 0.1.0 构建”**。它可能是打包环节重签（仅 v1）、
被替换的构建，或清单针对另一个构建。无论哪种，0.1.0 的构建与发布链路不可追溯，
必须按不可信产物处理。

## 2. 暴露范围

- 0.1.0 完整 ZIP：同时包含 JKS 与明文密码 → 发布私钥材料泄露。
- 该 ZIP 的网盘/聊天/私下分发副本：无法收回，只能公告受影响版本与指纹。
- Git 当前树与 `v0.1.0` tag：未包含 `.jks`/`.keystore`/`.apk`（已核查）。
- GitHub Release：v0.1.0 资产当前 404，无法确认历史是否公开。
- CI 日志：仓库未提供 0.1.0 的 CI 签名记录。

**结论：旧 keystore 必须视为已泄露。** 继续使用该密钥签名的“安全修复”不成立。

## 3. 迁移策略比较

| 策略 | 可行性 | 风险 | 结论 |
|---|---|---|---|
| A. 保留旧密钥继续发布 | 技术上可覆盖升级 | 私钥已泄露，攻击者可签发同身份 APK | **不可接受** |
| B. v3 密钥轮换 | 需旧私钥签 proof-of-rotation | 泄露的旧私钥也能伪造轮换证明，信任链已被污染 | 不能恢复可信身份 |
| C. 新 applicationId / 新发布身份 | 站外 APK 可行 | 老用户不能自动继承，需重装重登 | **推荐作为站外主路径** |
| D. 同包名换证书 + 卸载重装 | 可行但体验差 | 卸载可能删本地数据 | 仅在明确告知并做好迁移时使用 |

### 推荐决策

1. **立即停止分发含旧 JKS 的 0.1.0 完整包**，发布安全公告（受影响版本、证书指纹、处置建议）。
2. 0.2.0 起使用**新的正式发布身份**（推荐新 applicationId，如 `com.botchat.bot_chat.v2`），
   并明确告知：老用户需安装新应用并重新登录；服务端聊天记录不丢失。
3. 若进入 Google Play，启用 Play App Signing，由平台托管发布密钥；站外 APK 仍走新包名。
4. 不生成、不导出、不接收任何生产密钥到对话或仓库；由维护者在受控环境生成并离线备份。

### 升级矩阵（待真机验证）

| 起点 → 终点 | 预期 | 验证状态 |
|---|---|---|
| 全新安装 0.2.0（新包名） | 正常 | **未验证**（本环境无 Android 设备） |
| 0.1.0 → 0.2.0（同包名、旧证书） | 可覆盖，但证书已泄露 | **禁止发布** |
| 0.1.0 → 0.2.0（同包名、新证书） | 通常无法覆盖，需卸载 | **未验证** |
| 0.1.0 → 0.2.0（新包名） | 并存安装，需重新登录 | **未验证** |

> 规格要求“不得声称已验证”。本环境没有 Android 真机/模拟器，以上全部标记未验证。

## 4. 正式签名流程（维护者本地/CI）

```bash
# 1. 对齐（签名后不得再修改 APK）
zipalign -v -p 4 BotChat-unsigned.apk BotChat-aligned.apk

# 2. 签名（密码通过交互式提示或 CI Secret 注入，不写入命令行/日志）
apksigner sign --ks "$KEYSTORE_PATH" --ks-key-alias "$KEY_ALIAS" \
  --out BotChat-release.apk BotChat-aligned.apk

# 3. 验证并记录公开指纹
apksigner verify --verbose --print-certs BotChat-release.apk
python scripts/verify_apk.py BotChat-release.apk --expected-cert <正式证书SHA256>
sha256sum BotChat-release.apk
```

要求：keystore/密码/alias 仅存在于受保护 CI Secret 或离线安全存储；临时解码的 keystore
放 runner 临时目录并在任务结束删除；日志不得打印密码/Base64/含秘密命令；发布记录必须含
commit、构建时间、APK SHA-256、applicationId、versionCode/Name、证书 SHA-256、签名方案、
验证结果；构建前运行 `python scripts/scan_secrets.py .`，发现 `.jks`/`.env`/密码即阻断。

## 5. 用户自行签名（可选）

- 只使用官方发布的原始 APK 与其 SHA-256 校验值；
- 用户自行生成并保管 keystore，签名后文件使用新文件名，不覆盖原始 APK；
- 作者签名与用户签名身份不同，作者后续官方 APK 通常不能覆盖用户自行签名版本；
- 不得把用户 keystore/密码上传服务器或对话；自行签名不构成作者的安全审计或信任背书。

## 6. 验收状态

- [x] 已确定旧 APK 文件摘要、签名方案与证书指纹；
- [x] 已确认 0.1.0 完整包包含 JKS 与密码（泄露）；
- [x] 已形成策略比较与推荐路径（本文）；
- [ ] 维护者生成并离线备份新生产密钥（需维护者本人执行，AI 不生成）；
- [ ] CI 签名流程上线并验证；
- [ ] 真机覆盖升级/并存安装验证；
- [x] 0.2.0 文档与交付脚本不再包含密码或 JKS；
- [x] 增加 secret scanning 与构建前阻断。

## 7. 回滚

本文与工具改动可直接 `git revert`。若新包名方案出现严重问题，可临时发布“仅修复安全问题”
的同包名构建，但必须明确告知旧密钥已泄露，且不得称为安全修复。
