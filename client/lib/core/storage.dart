import 'dart:convert';
import 'dart:math';

import 'package:shared_preferences/shared_preferences.dart';

/// 一条已保存的服务器连接（地址 + 该服务器上登录过的账号 token）
class SavedServer {
  SavedServer({
    required this.baseUrl,
    required this.name,
    this.token,
    this.username,
    this.userId,
    this.serverId,
    this.fingerprint,
  });

  final String baseUrl;
  String name;
  String? token;
  String? username;
  String? userId;
  String? serverId;
  String? fingerprint;

  bool get hasSession => token != null && token!.isNotEmpty;

  Map<String, dynamic> toJson() => {
        'baseUrl': baseUrl,
        'name': name,
        'token': token,
        'username': username,
        'userId': userId,
        'serverId': serverId,
        'fingerprint': fingerprint,
      };

  factory SavedServer.fromJson(Map<String, dynamic> j) => SavedServer(
        baseUrl: j['baseUrl'] as String,
        name: (j['name'] as String?) ?? j['baseUrl'] as String,
        token: j['token'] as String?,
        username: j['username'] as String?,
        userId: j['userId'] as String?,
        serverId: j['serverId'] as String?,
        fingerprint: j['fingerprint'] as String?,
      );
}

/// 本地账号身份：独立于任何服务器，本地生成并持久化。
class LocalIdentity {
  LocalIdentity({required this.id, required this.name});
  final String id;
  final String name;
}

/// 轻量本地存储：服务器列表 + 各服务器登录态 + 上次打开的服务器 + 设备标识
class LocalStore {
  static const _kServers = 'botchat.servers.v1';
  static const _kLast = 'botchat.lastServer.v1';
  static const _kDeviceId = 'botchat.deviceId.v1';
  static const _kLocalId = 'botchat.localId.v1';
  static const _kLocalName = 'botchat.localName.v1';

  /// 本机设备标识：首次生成后持久化，用于服务器端的设备管理。
  Future<String> loadOrCreateDeviceId() async {
    final sp = await SharedPreferences.getInstance();
    final existing = sp.getString(_kDeviceId);
    if (existing != null && existing.isNotEmpty) return existing;
    final rnd = Random();
    final hex = List.generate(8, (_) => rnd.nextInt(16).toRadixString(16)).join();
    final id = 'dev_${DateTime.now().millisecondsSinceEpoch}_$hex';
    await sp.setString(_kDeviceId, id);
    return id;
  }

  /// 本地账号身份：首次生成后持久化，不依赖服务器。
  Future<LocalIdentity> loadOrCreateLocalIdentity() async {
    final sp = await SharedPreferences.getInstance();
    var id = sp.getString(_kLocalId);
    var name = sp.getString(_kLocalName);
    if (id == null || id.isEmpty) {
      final hex = List.generate(8, (_) => Random().nextInt(16).toRadixString(16)).join();
      id = 'local_$hex';
      await sp.setString(_kLocalId, id);
    }
    if (name == null || name.isEmpty) {
      name = '本机用户';
      await sp.setString(_kLocalName, name);
    }
    return LocalIdentity(id: id, name: name);
  }

  Future<List<SavedServer>> loadServers() async {
    final sp = await SharedPreferences.getInstance();
    final raw = sp.getString(_kServers);
    if (raw == null || raw.isEmpty) return [];
    try {
      final list = jsonDecode(raw) as List<dynamic>;
      return list
          .map((e) => SavedServer.fromJson(e as Map<String, dynamic>))
          .toList();
    } catch (_) {
      return [];
    }
  }

  Future<void> saveServers(List<SavedServer> servers) async {
    final sp = await SharedPreferences.getInstance();
    await sp.setString(
        _kServers, jsonEncode(servers.map((e) => e.toJson()).toList()));
  }

  Future<String?> loadLastServer() async {
    final sp = await SharedPreferences.getInstance();
    return sp.getString(_kLast);
  }

  Future<void> saveLastServer(String baseUrl) async {
    final sp = await SharedPreferences.getInstance();
    await sp.setString(_kLast, baseUrl);
  }
}
