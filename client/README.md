# Bot Chat 客户端

自托管聊天平台客户端 · Flutter 多平台（Android / Windows / Linux）

## 功能

- **多服务器管理**：可保存任意多个自托管服务器地址，随时切换（每个服务器账号独立）
- **账号体系**：注册 / 登录，JWT 持久化到本地，下次打开自动恢复
- **服务器与频道**：服务器列表、频道列表、创建服务器、创建频道
- **实时消息**：WebSocket 收发，在线人数，断线自动重连（指数退避 + 心跳）
- **历史消息**：进入频道拉取最近 50 条，滚到顶部加载更早
- **邀请制**：生成邀请码 / 用邀请码加入服务器
- **消息撤回**：长按自己的消息撤回（软删除）
- **发送兜底**：实时通道未连通时自动改走 HTTP 发送，不会丢消息

## 目录

```
client/
├── lib/
│   ├── main.dart                 入口
│   ├── core/
│   │   ├── api_client.dart       REST 封装 + 错误映射
│   │   ├── ws_client.dart        单频道 WS：重连/心跳
│   │   ├── storage.dart          服务器列表与登录态持久化
│   │   └── theme.dart            Material 3 主题
│   ├── models/models.dart        User / ChatServer / Channel / Message
│   ├── services/app_state.dart   全局状态（ChangeNotifier）
│   ├── screens/
│   │   ├── servers_screen.dart   服务器列表 + 添加服务器
│   │   ├── login_screen.dart     登录 / 注册
│   │   └── home_screen.dart      聊天主界面（频道 + 消息 + 输入）
│   └── widgets/
│       ├── message_bubble.dart   消息气泡
│       └── composer.dart         输入区
├── android/  windows/  linux/    平台工程（flutter create 生成）
└── pubspec.yaml
```

## 构建

环境变量（本机已装好的路径）：

```powershell
$env:JAVA_HOME         = 'D:\dev\sdk\java\jdk-17.0.21.1+2'
$env:ANDROID_HOME      = 'D:\dev\sdk\android-sdk'
$env:ANDROID_SDK_ROOT  = 'D:\dev\sdk\android-sdk'
$env:PUB_HOSTED_URL    = 'https://pub.flutter-io.cn'
$env:FLUTTER_STORAGE_BASE_URL = 'https://storage.flutter-io.cn'
$env:PATH              = "D:\dev\sdk\flutter\bin;$env:PATH"
```

### Android APK

```powershell
cd client
flutter pub get
flutter build apk --release
# 产物: build\app\outputs\flutter-apk\app-release.apk
```

### Windows 桌面

```powershell
flutter build windows --release
# 产物: build\windows\x64\runner\Release\bot_chat.exe
```

需要 Visual Studio 2022 Build Tools 的「使用 C++ 的桌面开发」工作负载。

### Linux 桌面

必须在 Linux 上构建（Flutter 不支持交叉编译 Linux）：

```bash
# Ubuntu/Debian 依赖
sudo apt install -y clang cmake ninja-build pkg-config libgtk-3-dev liblzma-dev
cd client
flutter pub get
flutter build linux --release
# 产物: build/linux/x64/release/bundle/
```

## 连接说明

- 服务器地址填 `http://IP:8765` 或 `https://域名`（会自动补全协议头）
- Android 已开启明文 HTTP 支持（`usesCleartextTraffic`），便于连自建服务器
- 首次进入某服务器需要注册该服务器上的独立账号（服务器之间不共享用户）
