/// 客户端 ↔ 服务端 真实链路集成测试（0.2.0）
///
/// 与 widget_test.dart 不同：这里**真的发 HTTP 和 WebSocket**，
/// 用来证明 ApiClient / ChannelSocket 的路径、字段名、解析与 0.2.0 服务端完全对齐。
///
/// 前置条件：
///   1. 服务端在 http://127.0.0.1:8765 运行，且处于**未初始化**状态；
///   2. 一次性初始化令牌文件位于 server/live_setup_token.txt
///      （服务端用 BOTCHAT_SETUP_TOKEN_FILE=./live_setup_token.txt 启动）。
///   服务端未启动、或令牌文件不存在时自动跳过（不会误报失败）。
///
/// 运行（先起服务端，再跑测试）：
///   flutter test test/live_integration_test.dart
library;

import 'dart:async';
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';

import 'package:bot_chat/core/api_client.dart';
import 'package:bot_chat/core/ws_client.dart';
import 'package:bot_chat/models/models.dart';

const kBase = 'http://127.0.0.1:8765';

String uniq(String prefix) =>
    '${prefix}_${DateTime.now().millisecondsSinceEpoch % 100000000}';

String _readSetupToken() {
  try {
    return File('../server/live_setup_token.txt').readAsStringSync().trim();
  } catch (_) {
    return '';
  }
}

void main() {
  var serverUp = false;
  var setupToken = '';

  // 完整流程里共享的状态（setupOwner 之后由第一个测试填充）
  String? ownerToken;
  String? channelId;

  setUpAll(() async {
    try {
      final h = await ApiClient(kBase).health();
      serverUp = h['status'] == 'ok';
    } catch (_) {
      serverUp = false;
    }
    if (serverUp) {
      setupToken = _readSetupToken();
    }
    // ignore: avoid_print
    print(serverUp
        ? '[live] 服务端可用，令牌${setupToken.isEmpty ? "缺失" : "就绪"}'
        : '[live] 服务端未运行，跳过');
  });

  test('0.2.0 完整流程：初始化 → 自动建服 → 单实例 → 消息 → 邀请注册', () async {
    if (!serverUp) {
      markTestSkipped('服务端未运行');
      return;
    }
    if (setupToken.isEmpty) {
      markTestSkipped('无初始化令牌（服务端可能已初始化）');
      return;
    }

    final api = ApiClient(kBase);
    final user = uniq('owner');

    // 1. 未初始化状态
    final status = await api.setupStatus();
    expect(status['initialized'], false);
    expect(status['single_server_mode'], true);

    // 2. 一次性初始化创建 owner
    final reg = await api.setupOwner(
      setupToken: setupToken,
      username: user,
      password: 'Passw0rd!123',
      displayName: '服主',
      serverName: '集成测试服务器',
    );
    expect(reg['access_token'], isA<String>());
    expect(api.token, isNotEmpty);
    ownerToken = api.token;
    expect((reg['user'] as Map)['account_type'], 'owner');

    // 3. 自动建服（owner 初始化时服务端自动创建唯一服务器）
    final servers = await api.listServers();
    expect(servers.length, 1);
    final srv = ChatServer.fromJson(servers.first as Map<String, dynamic>);
    expect(srv.name, '集成测试服务器');

    // 4. 单实例：建第二个服务器应 409
    await expectLater(
      api.createServer('第二个服务器'),
      throwsA(isA<ApiException>().having((e) => e.statusCode, 'status', 409)),
    );

    // 5. 自动生成的 general 频道 + 发消息
    final channels = await api.listChannels(srv.id);
    expect(channels.length, 1);
    channelId = Channel.fromJson(channels.first as Map<String, dynamic>).id;

    final sent = await api.sendMessage(channelId!, '0.2.0 消息 ✅');
    expect(Message.fromJson(sent).content, '0.2.0 消息 ✅');

    final history = await api.listMessages(channelId!);
    expect(
      history.map((e) => Message.fromJson(e as Map<String, dynamic>).content),
      contains('0.2.0 消息 ✅'),
    );

    // 6. 邀请码 + 第二个用户注册自动入服
    final invite = await api.createInvite(srv.id, maxUses: 1);
    expect(invite['code'], isA<String>());

    final api2 = ApiClient(kBase);
    await api2.register(
      username: uniq('member'),
      password: 'Passw0rd!123',
      inviteCode: invite['code'] as String,
    );
    final servers2 = await api2.listServers();
    expect(servers2.length, 1, reason: '邀请注册应自动加入服务器');
    expect(
      ChatServer.fromJson(servers2.first as Map<String, dynamic>).id,
      srv.id,
    );

    // 7. 无邀请码注册应 403（默认 invite 模式）
    final api3 = ApiClient(kBase);
    await expectLater(
      api3.register(username: uniq('nomember'), password: 'Passw0rd!123'),
      throwsA(isA<ApiException>().having((e) => e.statusCode, 'status', 403)),
    );
  });

  test('WebSocket：header 认证 → ready → 发消息 → 收到广播', () async {
    if (!serverUp) {
      markTestSkipped('服务端未运行');
      return;
    }
    if (ownerToken == null || channelId == null) {
      markTestSkipped('前置流程未完成（owner/channel 缺失）');
      return;
    }

    final api = ApiClient(kBase, token: ownerToken);
    final sock = ChannelSocket(api: api, channelId: channelId!);
    final readyC = Completer<int>();
    final msgC = Completer<WsEvent>();
    final statuses = <WsStatus>[];

    final statusSub = sock.statusStream.listen(statuses.add);
    final sub = sock.events.listen((e) {
      if (e.type == 'ready' && !readyC.isCompleted) {
        readyC.complete((e.data['online'] as num).toInt());
      }
      if (e.type == 'message' && !msgC.isCompleted) {
        msgC.complete(e);
      }
    });

    sock.connect();

    final online = await readyC.future.timeout(const Duration(seconds: 15));
    expect(online, greaterThanOrEqualTo(1), reason: 'ready 事件应带在线人数');

    sock.sendMessage('WS 实时消息 🚀');
    final evt = await msgC.future.timeout(const Duration(seconds: 15));
    expect(evt.data['content'], 'WS 实时消息 🚀');
    expect(evt.data['id'], isA<String>());
    expect(statuses, contains(WsStatus.connected));

    await sub.cancel();
    await statusSub.cancel();
    sock.dispose();
  });

  test('错误映射：错误密码 → UnauthorizedException', () async {
    if (!serverUp) {
      markTestSkipped('服务端未运行');
      return;
    }
    final api = ApiClient(kBase);
    await expectLater(
      api.login(username: 'definitely_not_exist_xyz', password: 'wrongpass123'),
      throwsA(isA<UnauthorizedException>()),
    );
  });

  test('WebSocket 断线重连：被服务端拒绝后进入重试状态', () async {
    if (!serverUp) {
      markTestSkipped('服务端未运行');
      return;
    }
    final api = ApiClient(kBase, token: 'invalid.token.value');
    final sock = ChannelSocket(api: api, channelId: 'no_such_channel');

    final seen = <WsStatus>[];
    final reconnecting = Completer<void>();
    final sub = sock.statusStream.listen((s) {
      seen.add(s);
      if (s == WsStatus.reconnecting && !reconnecting.isCompleted) {
        reconnecting.complete();
      }
    });

    sock.connect();
    await reconnecting.future.timeout(const Duration(seconds: 20));
    expect(seen, contains(WsStatus.connecting));
    expect(seen, contains(WsStatus.reconnecting));

    await sub.cancel();
    sock.dispose();
  });

  test('地址规范化：wsBase 与服务端一致', () {
    expect(ApiClient(kBase).wsBase, 'ws://127.0.0.1:8765');
  });
}
