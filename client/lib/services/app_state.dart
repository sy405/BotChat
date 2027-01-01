import 'dart:async';
import 'dart:math';

import 'package:flutter/foundation.dart';

import '../core/api_client.dart';
import '../core/storage.dart';
import '../core/ws_client.dart';
import '../models/models.dart';

/// 全局会话状态：多服务器管理 + 当前服务器/频道/消息/实时连接
class AppState extends ChangeNotifier {
  final LocalStore _store = LocalStore();

  List<SavedServer> savedServers = [];
  SavedServer? current;
  ApiClient? api;
  User? me;
  LocalIdentity? localIdentity;
  String? deviceId;

  List<ChatServer> guilds = [];
  List<Channel> channels = [];
  ChatServer? activeServer;
  Channel? activeChannel;
  List<Message> messages = [];

  ChannelSocket? _socket;
  StreamSubscription<WsEvent>? _evtSub;
  StreamSubscription<WsStatus>? _statusSub;

  WsStatus wsStatus = WsStatus.idle;
  int online = 0;
  bool busy = false;
  String? error;
  bool booted = false;
  String? _deviceId;

  bool get loggedIn => me != null;
  bool get hasChannel => activeChannel != null;

  // ---------------- 启动 ----------------
  Future<void> bootstrap() async {
    savedServers = await _store.loadServers();
    localIdentity = await _store.loadOrCreateLocalIdentity();
    deviceId = await _store.loadOrCreateDeviceId();
    booted = true;
    notifyListeners();

    final last = await _store.loadLastServer();
    if (last != null) {
      final match = savedServers.where((s) => s.baseUrl == last);
      if (match.isNotEmpty && match.first.hasSession) {
        await openServer(match.first, silent: true);
      }
    }
  }

  // ---------------- 服务器（已保存的连接） ----------------
  Future<SavedServer> addServer(String rawUrl, {String? name}) async {
    final url = ApiClient.normalize(rawUrl);
    if (url.isEmpty) throw ApiException(0, '服务器地址不能为空');
    if (ApiClient.isInsecurePublic(url) && !ApiClient.allowInsecureHttp) {
      throw ApiException(
          0,
          '公网服务器必须使用 https://（WebSocket 自动使用 wss://）。'
          '如确需明文测试，请用 --dart-define=BOTCHAT_ALLOW_INSECURE_HTTP=true 重新构建。');
    }

    // 先探活 + 拉连接描述（server_id / fingerprint），确认是 Bot Chat 服务端
    final probe = ApiClient(url);
    await probe.health();
    String? serverId;
    String? fingerprint;
    try {
      final conn = await probe.connectInfo();
      serverId = conn['server_id'] as String?;
      fingerprint = conn['server_fingerprint'] as String?;
    } catch (_) {
      // 旧服务端无 /connect，忽略
    }

    final existing = savedServers.where((s) => s.baseUrl == url);
    if (existing.isNotEmpty) {
      return existing.first;
    }
    final s = SavedServer(
      baseUrl: url,
      name: name?.trim().isNotEmpty == true ? name!.trim() : url,
      serverId: serverId,
      fingerprint: fingerprint,
    );
    savedServers = [...savedServers, s];
    await _store.saveServers(savedServers);
    notifyListeners();
    return s;
  }

  Future<void> removeServer(SavedServer s) async {
    savedServers = savedServers.where((e) => e.baseUrl != s.baseUrl).toList();
    await _store.saveServers(savedServers);
    if (current?.baseUrl == s.baseUrl) {
      await closeSession();
    }
    notifyListeners();
  }

  // ---------------- 打开 / 关闭会话 ----------------
  Future<void> openServer(SavedServer s, {bool silent = false}) async {
    current = s;
    api = ApiClient(s.baseUrl, token: s.token);
    me = s.userId == null ? null : null;
    error = null;
    if (!silent) {
      _safeNotify();
    }
    if (!s.hasSession) {
      me = null;
      notifyListeners();
      return;
    }

    // 指纹校验（TOFU）：首次记录，之后变化则拒绝（防中间人）
    try {
      final conn = await ApiClient(s.baseUrl).connectInfo();
      final fp = conn['server_fingerprint'] as String?;
      if (fp != null && fp.isNotEmpty) {
        if (s.fingerprint == null) {
          s.fingerprint = fp;
          await _store.saveServers(savedServers);
        } else if (s.fingerprint != fp) {
          error = '服务器指纹变化，可能不是同一台服务器。如确认无误，请删除该服务器后重新添加。';
          notifyListeners();
          return;
        }
      }
    } catch (_) {
      // /connect 失败（网络/旧服务端）不阻塞登录
    }

    try {
      await refreshMe();
      await loadGuilds();
      await _store.saveLastServer(s.baseUrl);
    } on UnauthorizedException {
      // token 过期：退回登录页
      s.token = null;
      await _store.saveServers(savedServers);
      me = null;
      notifyListeners();
    } catch (e) {
      error = e.toString();
      notifyListeners();
    }
  }

  Future<void> closeSession() async {
    _socket?.dispose();
    _socket = null;
    await _evtSub?.cancel();
    await _statusSub?.cancel();
    _evtSub = null;
    _statusSub = null;
    api = null;
    me = null;
    current = null;
    guilds = [];
    channels = [];
    activeServer = null;
    activeChannel = null;
    messages = [];
    wsStatus = WsStatus.idle;
    online = 0;
    notifyListeners();
  }

  Future<void> refreshMe() async {
    if (api == null) return;
    final j = await api!.me();
    me = User.fromJson(j);
    if (current != null) {
      current!.userId = me!.id;
      current!.username = me!.username;
      current!.token = api!.token;
      await _store.saveServers(savedServers);
    }
    notifyListeners();
  }

  /// 更新自己的昵称 / 头像。
  Future<void> updateProfile({String? displayName, String? avatarUrl}) async {
    if (api == null) return;
    final j = await api!.updateProfile(
      displayName: displayName,
      avatarUrl: avatarUrl,
    );
    me = User.fromJson(j);
    notifyListeners();
  }

  // ---------------- 设备 ----------------
  Future<String> _currentDeviceId() async {
    _deviceId ??= await _store.loadOrCreateDeviceId();
    return _deviceId!;
  }

  /// 登录后登记当前设备；失败静默（旧服务端无该接口时不影响登录）。
  Future<void> _registerCurrentDevice() async {
    try {
      final id = await _currentDeviceId();
      await api!.registerDevice(deviceId: id, deviceName: '我的设备');
    } catch (_) {}
  }

  Future<List<dynamic>> listDevices() async =>
      api == null ? [] : await api!.listDevices();

  Future<void> activateDevice(String deviceId) async {
    if (api == null) return;
    await api!.activateDevice(deviceId);
  }

  Future<void> removeDevice(String deviceId) async {
    if (api == null) return;
    await api!.removeDevice(deviceId);
  }

  // ---------------- 成员管理 ----------------
  Future<List<dynamic>> listMembers({String? q}) async =>
      activeServer == null
          ? []
          : await api!.listMembers(activeServer!.id, q: q);

  Future<void> updateMember(String userId,
      {String? role, bool? isActive}) async {
    if (api == null || activeServer == null) return;
    await api!.updateMember(activeServer!.id, userId,
        role: role, isActive: isActive);
  }

  Future<void> kickMember(String userId) async {
    if (api == null || activeServer == null) return;
    await api!.removeMember(activeServer!.id, userId);
  }

  Future<void> transferOwnership(String newOwnerId) async {
    if (api == null || activeServer == null) return;
    await api!.transferOwnership(activeServer!.id, newOwnerId);
  }

  /// 创建（或获取）与某人的私聊频道并切过去。
  Future<void> openDm(String peerUserId) async {
    if (api == null) return;
    final j = await api!.createDm(peerUserId);
    final ch = Channel.fromJson(j);
    if (!channels.any((c) => c.id == ch.id)) {
      channels = [...channels, ch];
    }
    await selectChannel(ch);
  }

  /// 分块上传附件到当前频道，完成后发一条引用附件的消息。
  Future<void> uploadAttachment(
    String fileName,
    List<int> bytes, {
    String? mimeType,
  }) async {
    if (api == null || activeChannel == null) return;
    final init = await api!.initUpload(
      channelId: activeChannel!.id,
      fileName: fileName,
      size: bytes.length,
      mimeType: mimeType,
    );
    final uploadId = init['upload_id'] as String;
    final cs = (init['chunk_size'] as num?)?.toInt() ?? (1024 * 1024);
    for (var i = 0; i < bytes.length; i += cs) {
      final end = (i + cs < bytes.length) ? i + cs : bytes.length;
      await api!.uploadChunk(uploadId, i ~/ cs, bytes.sublist(i, end));
    }
    final att = await api!.completeUpload(uploadId);
    final j = await api!.sendMessage(
      activeChannel!.id,
      fileName,
      clientMsgId: _newClientMsgId(),
      attachmentId: att['id'] as String,
    );
    final m = Message.fromJson(j, authorName: me?.name);
    messages = [...messages, m];
    notifyListeners();
  }

  // ---------------- 服务器初始化 ----------------
  Future<Map<String, dynamic>> setupStatus() async {
    if (api == null) throw ApiException(0, '服务器会话未初始化，请重新添加服务器');
    return await api!.setupStatus();
  }

  Future<void> setupOwner({
    required String setupToken,
    required String username,
    required String password,
    String? displayName,
    String? serverName,
  }) async {
    _runBusy(() async {
      final cur = current;
      if (cur == null) throw ApiException(0, '服务器会话未初始化，请重新添加服务器');
      final data = await api!.setupOwner(
        setupToken: setupToken,
        username: username,
        password: password,
        displayName: displayName,
        serverName: serverName,
      );
      me = User.fromJson(data['user'] as Map<String, dynamic>);
      cur
        ..token = api!.token
        ..username = me!.username
        ..userId = me!.id;
      await _store.saveServers(savedServers);
      await loadGuilds();
      await _registerCurrentDevice();
      await _store.saveLastServer(current!.baseUrl);
    });
    await _awaitBusy();
  }

  // ---------------- 认证 ----------------
  Future<void> login(String username, String password) async {
    _runBusy(() async {
      final cur = current;
      if (cur == null) throw ApiException(0, '服务器会话未初始化，请重新添加服务器');
      final data = await api!.login(username: username, password: password);
      me = User.fromJson(data['user'] as Map<String, dynamic>);
      cur
        ..token = api!.token
        ..username = me!.username
        ..userId = me!.id;
      await _store.saveServers(savedServers);
      await loadGuilds();
      await _registerCurrentDevice();
      await _store.saveLastServer(current!.baseUrl);
    });
    await _awaitBusy();
  }

  Future<void> register(String username, String password,
      {String? email, String? displayName, String? inviteCode}) async {
    _runBusy(() async {
      final cur = current;
      if (cur == null) throw ApiException(0, '服务器会话未初始化，请重新添加服务器');
      final data = await api!.register(
          username: username,
          password: password,
          email: email,
          displayName: displayName,
          inviteCode: inviteCode);
      final userJson = data['user'];
      if (userJson is! Map<String, dynamic>) {
        throw ApiException(0, '注册响应异常，请检查服务器版本');
      }
      me = User.fromJson(userJson);
      cur
        ..token = api!.token
        ..username = me!.username
        ..userId = me!.id;
      await _store.saveServers(savedServers);
      await loadGuilds();
      await _registerCurrentDevice();
      await _store.saveLastServer(current!.baseUrl);
    });
    await _awaitBusy();
  }

  Future<void> logout() async {
    if (current != null) {
      current!.token = null;
      current!.userId = null;
      current!.username = null;
      await _store.saveServers(savedServers);
    }
    await closeSession();
  }

  // ---------------- 服务器 / 频道 ----------------
  Future<void> loadGuilds() async {
    if (api == null) return;
    final list = await api!.listServers();
    guilds = list
        .map((e) => ChatServer.fromJson(e as Map<String, dynamic>))
        .toList();
    if (guilds.isNotEmpty) {
      final keep = activeServer == null
          ? null
          : guilds.where((g) => g.id == activeServer!.id);
      final target = (keep != null && keep.isNotEmpty) ? keep.first : guilds.first;
      await selectServer(target);
    } else {
      channels = [];
      activeServer = null;
      activeChannel = null;
    }
    notifyListeners();
  }

  Future<void> selectServer(ChatServer s) async {
    activeServer = s;
    channels = [];
    activeChannel = null;
    messages = [];
    notifyListeners();
    final list = await api!.listChannels(s.id);
    channels =
        list.map((e) => Channel.fromJson(e as Map<String, dynamic>)).toList();
    notifyListeners();
    if (channels.isNotEmpty) {
      await selectChannel(channels.first);
    }
  }

  Future<void> createServer(String name, {String? description}) async {
    _runBusy(() async {
      final j = await api!.createServer(name, description: description);
      final created = ChatServer.fromJson(j);
      await loadGuilds();
      final m = guilds.where((g) => g.id == created.id);
      if (m.isNotEmpty) await selectServer(m.first);
    });
    await _awaitBusy();
  }

  Future<void> createChannel(String name, {String? topic}) async {
    if (activeServer == null) return;
    _runBusy(() async {
      await api!.createChannel(activeServer!.id, name, topic: topic);
      final list = await api!.listChannels(activeServer!.id);
      channels =
          list.map((e) => Channel.fromJson(e as Map<String, dynamic>)).toList();
      notifyListeners();
    });
    await _awaitBusy();
  }

  Future<void> selectChannel(Channel c) async {
    activeChannel = c;
    messages = [];
    online = 0;
    notifyListeners();

    await _loadHistory();
    _connectSocket();
  }

  Future<void> _loadHistory() async {
    if (api == null || activeChannel == null) return;
    try {
      final list = await api!.listMessages(activeChannel!.id, limit: 50);
      messages = list
          .map((e) => Message.fromJson(e as Map<String, dynamic>,
              authorName: null))
          .toList();
      notifyListeners();
    } catch (e) {
      error = '加载历史消息失败：$e';
      notifyListeners();
    }
  }

  Future<void> loadOlder() async {
    if (api == null || activeChannel == null || messages.isEmpty) return;
    final oldest = messages.first;
    try {
      final list = await api!.listMessages(activeChannel!.id,
          limit: 50, before: oldest.id);
      final older = list
          .map((e) => Message.fromJson(e as Map<String, dynamic>))
          .toList();
      messages = [...older, ...messages];
      notifyListeners();
    } catch (_) {}
  }

  // ---------------- 实时 ----------------
  void _connectSocket() {
    _socket?.dispose();
    _evtSub?.cancel();
    _statusSub?.cancel();
    if (api == null || activeChannel == null) return;

    final sock = ChannelSocket(api: api!, channelId: activeChannel!.id);
    _socket = sock;
    wsStatus = WsStatus.connecting;
    notifyListeners();

    _statusSub = sock.statusStream.listen((s) {
      final wasReconnecting = wsStatus == WsStatus.reconnecting;
      wsStatus = s;
      notifyListeners();
      // 断线重连成功后，补拉断开期间漏掉的消息
      if (s == WsStatus.connected && wasReconnecting) {
        _catchUp();
      }
    });
    _evtSub = sock.events.listen((evt) {
      switch (evt.type) {
        case 'ready':
          online = (evt.data['online'] as num?)?.toInt() ?? 1;
          notifyListeners();
        case 'message':
          final m = Message.fromJson(evt.data);
          if (!messages.any((x) => x.id == m.id)) {
            messages = [...messages, m];
            notifyListeners();
          }
        case 'message_updated':
          final uid = evt.data['id'] as String?;
          final ucontent = evt.data['content'] as String?;
          if (uid != null && ucontent != null) {
            messages = [
              for (final m in messages)
                m.id == uid ? m.copyWith(content: ucontent) : m,
            ];
            notifyListeners();
          }
        case 'message_deleted':
          final did = evt.data['id'] as String?;
          if (did != null) {
            messages = messages.where((m) => m.id != did).toList();
            notifyListeners();
          }
        case 'error':
          error = (evt.data['detail'] as String?) ?? '实时通道错误';
          notifyListeners();
      }
    });
    sock.connect();
  }

  void reconnect() {
    if (_socket != null && wsStatus != WsStatus.connected) {
      _socket!.connect();
    }
  }

  String _newClientMsgId() {
    final rnd = Random();
    final hex =
        List.generate(8, (_) => rnd.nextInt(16).toRadixString(16)).join();
    return 'cmsg_${DateTime.now().millisecondsSinceEpoch}_$hex';
  }

  /// 重连后补拉缺失消息（幂等：按消息 id 去重）。
  Future<void> _catchUp() async {
    if (api == null || activeChannel == null) return;
    try {
      final j = await api!.listMessages(activeChannel!.id, limit: 50);
      final existing = messages.map((m) => m.id).toSet();
      final fresh = j
          .map((e) => Message.fromJson(e as Map<String, dynamic>))
          .where((m) => !existing.contains(m.id))
          .toList();
      if (fresh.isNotEmpty) {
        messages = [...messages, ...fresh];
        notifyListeners();
      }
    } catch (_) {
      // 补拉失败不打断会话
    }
  }

  /// 发消息：实时通道可用走 WS，否则退回 HTTP（带幂等键，重试不重复）
  Future<void> sendMessage(String text) async {
    final content = text.trim();
    if (content.isEmpty || activeChannel == null || api == null) return;
    final clientMsgId = _newClientMsgId();

    if (_socket != null && wsStatus == WsStatus.connected) {
      _socket!.sendMessage(content, clientMsgId: clientMsgId);
      return;
    }
    try {
      final j = await api!.sendMessage(activeChannel!.id, content,
          clientMsgId: clientMsgId);
      final m = Message.fromJson(j, authorName: me?.name);
      messages = [...messages, m];
      notifyListeners();
    } catch (e) {
      error = '发送失败：$e';
      notifyListeners();
    }
  }

  Future<void> deleteMessage(Message m) async {
    if (api == null) return;
    try {
      await api!.deleteMessage(m.id);
      messages = messages.where((x) => x.id != m.id).toList();
      notifyListeners();
    } catch (e) {
      error = '删除失败：$e';
      notifyListeners();
    }
  }

  Future<void> editMessage(Message m, String content) async {
    if (api == null) return;
    try {
      await api!.editMessage(m.id, content);
      // 服务端会广播 message_updated，这里乐观更新即可由事件兜底
    } catch (e) {
      error = '编辑失败：$e';
      notifyListeners();
    }
  }

  // ---------------- 邀请 ----------------
  Future<String> createInvite() async {
    if (api == null || activeServer == null) {
      throw ApiException(0, '请先选择服务器');
    }
    final j = await api!.createInvite(activeServer!.id);
    return j['code'] as String;
  }

  Future<void> joinByInvite(String code) async {
    _runBusy(() async {
      await api!.joinByInvite(code.trim());
      await loadGuilds();
    });
    await _awaitBusy();
  }

  // ---------------- 工具 ----------------
  void _runBusy(Future<void> Function() fn) {
    busy = true;
    error = null;
    notifyListeners();
    _busyFutures.add(fn());
  }

  final List<Future<void>> _busyFutures = [];

  Future<void> _awaitBusy() async {
    if (_busyFutures.isEmpty) return;
    final f = _busyFutures.removeAt(0);
    try {
      await f;
    } catch (e) {
      error = e.toString();
    } finally {
      busy = false;
      notifyListeners();
    }
  }

  void clearError() {
    error = null;
    notifyListeners();
  }

  void _safeNotify() {
    notifyListeners();
  }

  @override
  void dispose() {
    _socket?.dispose();
    _evtSub?.cancel();
    _statusSub?.cancel();
    super.dispose();
  }
}
