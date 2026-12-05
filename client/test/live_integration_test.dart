/// 客户端 ↔ 服务端 真实链路集成测试
///
/// 与 widget_test.dart 不同：这里**真的发 HTTP 和 WebSocket**，
/// 用来证明 ApiClient / ChannelSocket 的路径、字段名、解析与服务端完全对齐。
///
/// 前置条件：服务端在 http://127.0.0.1:8765 运行。
/// 服务端未启动时自动跳过（不会误报失败）。
///
/// 运行：
///   flutter test test/live_integration_test.dart
library;

import 'dart:async';

import 'package:flutter_test/flutter_test.dart';

import 'package:bot_chat/core/api_client.dart';
import 'package:bot_chat/core/ws_client.dart';
import 'package:bot_chat/models/models.dart';

const kBase = 'http://127.0.0.1:8765';

String uniq(String prefix) =>
    '${prefix}_${DateTime.now().millisecondsSinceEpoch % 100000000}';

void main() {
  var serverUp = false;

  setUpAll(() async {
    try {
      final h = await ApiClient(kBase).health();
      serverUp = h['status'] == 'ok';
    } catch (_) {
      serverUp = false;
    }
    // ignore: avoid_print
    print(serverUp ? '[live] 服务端可用，开始真实链路测试' : '[live] 服务端未运行，跳过');
  });

  test('HTTP：注册 → me → 建服 → 频道 → 消息 → 邀请码', () async {
    if (!serverUp) {
      markTestSkipped('服务端未运行');
      return;
    }

    final api = ApiClient(kBase);
    final user = uniq('ituser');

    // 1. 注册
    final reg = await api.register(
        username: user, password: 'Passw0rd!123', displayName: '集成测试');
    expect(reg['access_token'], isA<String>());
    expect(api.token, isNotEmpty);
    expect((reg['user'] as Map)['username'], user);

    // 2. me
    final meJson = await api.me();
    final me = User.fromJson(meJson);
    expect(me.username, user);
    expect(me.name, '集成测试');

    // 3. 新建服务器（普通用户没有自动服务器）
    final srvJson = await api.createServer('集成测试服务器', description: 'live test');
    final srv = ChatServer.fromJson(srvJson);
    expect(srv.name, '集成测试服务器');
    expect(srv.ownerId, me.id);

    // 4. 服务器列表包含它
    final list = await api.listServers();
    expect(list.map((e) => ChatServer.fromJson(e).id), contains(srv.id));

    // 5. 自动生成的 general 频道
    final chJson = await api.listChannels(srv.id);
    final channels =
        chJson.map((e) => Channel.fromJson(e as Map<String, dynamic>)).toList();
    expect(channels.length, 1);
    expect(channels.first.name, 'general');
    final generalId = channels.first.id;

    // 6. 新建频道
    final newCh = Channel.fromJson(await api.createChannel(srv.id, 'chat'));
    expect(newCh.name, 'chat');
    expect(newCh.serverId, srv.id);

    // 7. 发消息 + 拉历史
    final sent = await api.sendMessage(generalId, '集成测试消息 ✅');
    final msg = Message.fromJson(sent);
    expect(msg.content, '集成测试消息 ✅');
    expect(msg.authorId, me.id);

    final history = await api.listMessages(generalId);
    expect(history.map((e) => Message.fromJson(e).id), contains(msg.id));

    // 8. 生成邀请码，第二个用户加入
    final invite = await api.createInvite(srv.id, maxUses: 1);
    expect(invite['code'], isA<String>());

    final api2 = ApiClient(kBase);
    await api2.register(username: uniq('itjoin'), password: 'Passw0rd!123');
    final joined = await api2.joinByInvite(invite['code'] as String);
    expect((joined as Map)['id'], srv.id);

    // 9. 新成员能读该频道消息（权限链路）
    final history2 = await api2.listMessages(generalId);
    expect(history2.map((e) => Message.fromJson(e).id), contains(msg.id));

    // 10. 非成员越权应被拒
    final api3 = ApiClient(kBase);
    await api3.register(username: uniq('itout'), password: 'Passw0rd!123');
    await expectLater(
      api3.listChannels(srv.id),
      throwsA(isA<ApiException>().having((e) => e.statusCode, 'status', 403)),
    );
  });

  test('WebSocket：ready → 发消息 → 收到广播', () async {
    if (!serverUp) {
      markTestSkipped('服务端未运行');
      return;
    }

    final api = ApiClient(kBase);
    await api.register(username: uniq('itws'), password: 'Passw0rd!123');
    final srv = ChatServer.fromJson(await api.createServer('WS 测试服'));
    final channels = await api.listChannels(srv.id);
    final generalId = Channel.fromJson(channels.first as Map<String, dynamic>).id;

    final sock = ChannelSocket(api: api, channelId: generalId);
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
    expect(evt.data['author_name'], isNotNull);
    expect(evt.data['id'], isA<String>());

    // 消息确实落库（WS 写入的是数据库，不是内存转发）
    final history = await api.listMessages(generalId);
    final contents = history
        .map((e) => Message.fromJson(e as Map<String, dynamic>).content)
        .toList();
    expect(contents, contains('WS 实时消息 🚀'));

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
    // 故意用无效 token：服务端会以 4401 关闭，客户端应转入 reconnecting 并持续重试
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
