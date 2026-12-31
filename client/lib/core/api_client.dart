import 'dart:convert';

import 'package:http/http.dart' as http;

/// 服务端返回的业务错误
class ApiException implements Exception {
  ApiException(this.statusCode, this.message);
  final int statusCode;
  final String message;

  @override
  String toString() => message;
}

/// 会话失效（token 过期 / 用户被禁）
class UnauthorizedException extends ApiException {
  UnauthorizedException(super.statusCode, super.message);
}

/// Bot Chat HTTP 客户端。一个实例绑定一个服务器地址。
class ApiClient {
  ApiClient(this.baseUrl, {this.token});

  /// 形如 http://127.0.0.1:8765（已规范化，无尾斜杠）
  final String baseUrl;
  String? token;

  /// 编译时开关：默认拒绝公网明文 HTTP；本地开发可加
  /// --dart-define=BOTCHAT_ALLOW_INSECURE_HTTP=true 临时放开。
  static const bool allowInsecureHttp =
      bool.fromEnvironment('BOTCHAT_ALLOW_INSECURE_HTTP');

  static bool _isPrivateHost(String host) {
    if (host == 'localhost' || host == '127.0.0.1' || host == '::1') {
      return true;
    }
    if (host.endsWith('.local') || host.endsWith('.lan')) return true;
    final parts = host.split('.');
    if (parts.length == 4) {
      final a = int.tryParse(parts[0]);
      final b = int.tryParse(parts[1]);
      if (a != null && b != null) {
        if (a == 10) return true;
        if (a == 192 && b == 168) return true;
        if (a == 172 && b >= 16 && b <= 31) return true;
        if (a == 169 && b == 254) return true;
      }
    }
    return false;
  }

  /// 是否是把明文 HTTP 用在公网地址上（生产默认拒绝）。
  static bool isInsecurePublic(String normalized) {
    final uri = Uri.tryParse(normalized);
    if (uri == null || uri.scheme != 'http' || uri.host.isEmpty) return false;
    return !_isPrivateHost(uri.host);
  }

  static String normalize(String raw) {
    var s = raw.trim();
    if (s.isEmpty) return s;
    if (!s.startsWith('http://') && !s.startsWith('https://')) {
      s = 'http://$s';
    }
    while (s.endsWith('/')) {
      s = s.substring(0, s.length - 1);
    }
    return s;
  }

  /// ws(s) 地址，供 WebSocket 复用同一主机
  String get wsBase {
    if (baseUrl.startsWith('https://')) {
      return 'wss://${baseUrl.substring(8)}';
    }
    if (baseUrl.startsWith('http://')) {
      return 'ws://${baseUrl.substring(7)}';
    }
    return baseUrl;
  }

  Map<String, String> get _headers => {
        'Content-Type': 'application/json',
        if (token != null && token!.isNotEmpty) 'Authorization': 'Bearer $token',
      };

  Uri _uri(String path, [Map<String, dynamic>? query]) {
    final u = Uri.parse('$baseUrl$path');
    if (query == null || query.isEmpty) return u;
    return u.replace(queryParameters: {
      ...u.queryParameters,
      for (final e in query.entries) e.key: '${e.value}',
    });
  }

  Future<dynamic> _send(
    String method,
    String path, {
    Map<String, dynamic>? body,
    Map<String, dynamic>? query,
    Duration timeout = const Duration(seconds: 20),
  }) async {
    late http.Response resp;
    final uri = _uri(path, query);
    try {
      switch (method) {
        case 'GET':
          resp = await http.get(uri, headers: _headers).timeout(timeout);
        case 'POST':
          resp = await http
              .post(uri, headers: _headers, body: jsonEncode(body ?? {}))
              .timeout(timeout);
        case 'PATCH':
          resp = await http
              .patch(uri, headers: _headers, body: jsonEncode(body ?? {}))
              .timeout(timeout);
        case 'DELETE':
          resp = await http.delete(uri, headers: _headers).timeout(timeout);
        default:
          throw ApiException(0, '不支持的方法 $method');
      }
    } on ApiException {
      rethrow;
    } catch (e) {
      throw ApiException(0, '无法连接服务器（$baseUrl）：$e');
    }

    if (resp.statusCode == 401) {
      throw UnauthorizedException(401, _messageOf(resp));
    }
    if (resp.statusCode >= 400) {
      throw ApiException(resp.statusCode, _messageOf(resp));
    }
    if (resp.body.isEmpty) return null;
    return jsonDecode(utf8.decode(resp.bodyBytes));
  }

  String _messageOf(http.Response resp) {
    try {
      final data = jsonDecode(utf8.decode(resp.bodyBytes));
      if (data is Map && data['detail'] != null) {
        final d = data['detail'];
        if (d is String) return d;
        return d.toString();
      }
    } catch (_) {}
    return 'HTTP ${resp.statusCode}';
  }

  // ---------------- 服务器初始化 ----------------
  Future<Map<String, dynamic>> setupStatus() async =>
      await _send('GET', '/api/setup/status') as Map<String, dynamic>;

  Future<Map<String, dynamic>> setupOwner({
    required String setupToken,
    required String username,
    required String password,
    String? email,
    String? displayName,
    String? serverName,
  }) async {
    final data = await _send('POST', '/api/setup/owner', body: {
      'token': setupToken,
      'username': username,
      'password': password,
      if (email != null && email.isNotEmpty) 'email': email,
      if (displayName != null && displayName.isNotEmpty)
        'display_name': displayName,
      if (serverName != null && serverName.isNotEmpty) 'server_name': serverName,
    }) as Map<String, dynamic>;
    token = data['access_token'] as String?;
    return data;
  }

  // ---------------- 认证 ----------------
  Future<Map<String, dynamic>> register({
    required String username,
    required String password,
    String? email,
    String? displayName,
    String? inviteCode,
  }) async {
    final data = await _send('POST', '/api/auth/register', body: {
      'username': username,
      'password': password,
      if (email != null && email.isNotEmpty) 'email': email,
      if (displayName != null && displayName.isNotEmpty) 'display_name': displayName,
      if (inviteCode != null && inviteCode.isNotEmpty) 'invite_code': inviteCode,
    }) as Map<String, dynamic>;
    token = data['access_token'] as String?;
    return data;
  }

  Future<Map<String, dynamic>> login({
    required String username,
    required String password,
  }) async {
    final data = await _send('POST', '/api/auth/login', body: {
      'username': username,
      'password': password,
    }) as Map<String, dynamic>;
    token = data['access_token'] as String?;
    return data;
  }

  Future<Map<String, dynamic>> me() async =>
      await _send('GET', '/api/auth/me') as Map<String, dynamic>;

  Future<Map<String, dynamic>> updateProfile({
    String? displayName,
    String? avatarUrl,
  }) async {
    final body = <String, dynamic>{
      if (displayName != null) 'display_name': displayName,
      if (avatarUrl != null) 'avatar_url': avatarUrl,
    };
    return await _send('PATCH', '/api/auth/me', body: body)
        as Map<String, dynamic>;
  }

  // ---------------- 服务器 ----------------
  Future<List<dynamic>> listServers() async =>
      await _send('GET', '/api/servers') as List<dynamic>;

  Future<Map<String, dynamic>> createServer(String name, {String? description}) async =>
      await _send('POST', '/api/servers',
          body: {'name': name, if (description != null) 'description': description})
          as Map<String, dynamic>;

  Future<void> deleteServer(String serverId) async =>
      await _send('DELETE', '/api/servers/$serverId');

  // ---------------- 成员管理 ----------------
  Future<List<dynamic>> listMembers(String serverId, {String? q}) async =>
      await _send('GET', '/api/servers/$serverId/members',
          query: q != null && q.isNotEmpty ? {'q': q} : null) as List<dynamic>;

  Future<Map<String, dynamic>> updateMember(
    String serverId,
    String userId, {
    String? role,
    bool? isActive,
  }) async =>
      await _send('PATCH', '/api/servers/$serverId/members/$userId', body: {
        if (role != null) 'role': role,
        if (isActive != null) 'is_active': isActive,
      }) as Map<String, dynamic>;

  Future<void> removeMember(String serverId, String userId) async =>
      await _send('DELETE', '/api/servers/$serverId/members/$userId');

  Future<Map<String, dynamic>> transferOwnership(
          String serverId, String newOwnerId) async =>
      await _send('POST', '/api/servers/$serverId/transfer',
          body: {'new_owner_id': newOwnerId}) as Map<String, dynamic>;

  // ---------------- 频道 ----------------
  Future<List<dynamic>> listChannels(String serverId) async =>
      await _send('GET', '/api/servers/$serverId/channels') as List<dynamic>;

  Future<Map<String, dynamic>> createChannel(String serverId, String name,
          {String? topic}) async =>
      await _send('POST', '/api/channels/server/$serverId',
          body: {'name': name, if (topic != null) 'topic': topic})
          as Map<String, dynamic>;

  Future<void> deleteChannel(String channelId) async =>
      await _send('DELETE', '/api/channels/$channelId');

  Future<Map<String, dynamic>> createDm(String peerUserId) async =>
      await _send('POST', '/api/channels/dm', body: {'peer_user_id': peerUserId})
          as Map<String, dynamic>;

  // ---------------- 消息 ----------------
  Future<List<dynamic>> listMessages(String channelId,
          {int limit = 50, String? before}) async =>
      await _send('GET', '/api/messages/channel/$channelId',
          query: {'limit': limit, if (before != null) 'before': before})
          as List<dynamic>;

  Future<Map<String, dynamic>> sendMessage(String channelId, String content,
          {String? clientMsgId, String? attachmentId}) async =>
      await _send('POST', '/api/messages/channel/$channelId', body: {
        'content': content,
        if (clientMsgId != null) 'client_msg_id': clientMsgId,
        if (attachmentId != null) 'attachment_id': attachmentId,
      }) as Map<String, dynamic>;

  Future<void> deleteMessage(String messageId) async =>
      await _send('DELETE', '/api/messages/$messageId');

  Future<Map<String, dynamic>> editMessage(String messageId, String content) async =>
      await _send('PATCH', '/api/messages/$messageId',
          body: {'content': content}) as Map<String, dynamic>;

  // ---------------- 邀请 ----------------
  Future<Map<String, dynamic>> createInvite(String serverId, {int maxUses = 0}) async =>
      await _send('POST', '/api/invites/server/$serverId',
          query: {'max_uses': maxUses}) as Map<String, dynamic>;

  Future<Map<String, dynamic>> joinByInvite(String code) async =>
      await _send('POST', '/api/invites/join', body: {'code': code})
          as Map<String, dynamic>;

  // ---------------- 健康检查 ----------------
  Future<Map<String, dynamic>> health() async =>
      await _send('GET', '/health', timeout: const Duration(seconds: 8))
          as Map<String, dynamic>;

  // ---------------- 连接描述 ----------------
  Future<Map<String, dynamic>> connectInfo() async =>
      await _send('GET', '/connect', timeout: const Duration(seconds: 8))
          as Map<String, dynamic>;

  // ---------------- 设备管理 ----------------
  Future<Map<String, dynamic>> registerDevice({
    required String deviceId,
    required String deviceName,
  }) async =>
      await _send('POST', '/api/devices/register', body: {
        'device_id': deviceId,
        'device_name': deviceName,
      }) as Map<String, dynamic>;

  Future<List<dynamic>> listDevices() async =>
      await _send('GET', '/api/devices') as List<dynamic>;

  Future<Map<String, dynamic>> activateDevice(String deviceId) async =>
      await _send('POST', '/api/devices/$deviceId/activate')
          as Map<String, dynamic>;

  Future<void> removeDevice(String deviceId) async =>
      await _send('DELETE', '/api/devices/$deviceId');

  // ---------------- 附件 ----------------
  Future<Map<String, dynamic>> initUpload({
    required String channelId,
    required String fileName,
    required int size,
    String? mimeType,
  }) async =>
      await _send('POST', '/api/attachments/init', body: {
        'channel_id': channelId,
        'file_name': fileName,
        'size': size,
        if (mimeType != null) 'mime_type': mimeType,
      }) as Map<String, dynamic>;

  Future<void> uploadChunk(
      String uploadId, int chunkIndex, List<int> bytes) async {
    final uri = _uri('/api/attachments/upload/$uploadId/$chunkIndex');
    final resp = await http
        .put(uri, headers: {
          'Content-Type': 'application/octet-stream',
          if (token != null && token!.isNotEmpty) 'Authorization': 'Bearer $token',
        }, body: bytes)
        .timeout(const Duration(seconds: 60));
    if (resp.statusCode >= 400) {
      throw ApiException(resp.statusCode, _messageOf(resp));
    }
  }

  Future<Map<String, dynamic>> completeUpload(String uploadId) async =>
      await _send('POST', '/api/attachments/upload/$uploadId/complete')
          as Map<String, dynamic>;

  Future<List<dynamic>> listAttachments(String channelId) async =>
      await _send('GET', '/api/attachments/channel/$channelId')
          as List<dynamic>;

  String attachmentUrl(String attachmentId) =>
      '$baseUrl/api/attachments/$attachmentId';

  // ---------------- E2EE ----------------
  Future<Map<String, dynamic>> uploadPrekey(String bundle) async =>
      await _send('PUT', '/api/e2ee/prekey', body: {'bundle': bundle})
          as Map<String, dynamic>;

  Future<Map<String, dynamic>> getPrekey(String userId) async =>
      await _send('GET', '/api/e2ee/prekey/$userId') as Map<String, dynamic>;
}
