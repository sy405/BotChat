import 'package:flutter_test/flutter_test.dart';

import 'package:bot_chat/core/api_client.dart';
import 'package:bot_chat/models/models.dart';

void main() {
  group('ApiClient.normalize', () {
    test('自动补全协议头', () {
      expect(ApiClient.normalize('127.0.0.1:8765'), 'http://127.0.0.1:8765');
    });

    test('保留 https 并去掉尾部斜杠', () {
      expect(ApiClient.normalize('https://chat.example.com/'), 'https://chat.example.com');
    });

    test('空串原样返回', () {
      expect(ApiClient.normalize('   '), '');
    });
  });

  group('wsBase', () {
    test('http 映射为 ws', () {
      final c = ApiClient('http://127.0.0.1:8765');
      expect(c.wsBase, 'ws://127.0.0.1:8765');
    });

    test('https 映射为 wss', () {
      final c = ApiClient('https://chat.example.com');
      expect(c.wsBase, 'wss://chat.example.com');
    });
  });

  group('Message.fromJson', () {
    test('解析服务端字段', () {
      final m = Message.fromJson({
        'id': 'abc123',
        'channel_id': 'ch1',
        'author_id': 'u1',
        'content': '你好',
        'created_at': '2026-12-05T09:00:00Z',
      }, authorName: '阿狸');
      expect(m.id, 'abc123');
      expect(m.content, '你好');
      expect(m.authorName, '阿狸');
      expect(m.createdAt.isUtc, isFalse); // 已转本地时间
    });
  });

  group('Channel / ChatServer 解析', () {
    test('频道字段', () {
      final c = Channel.fromJson({
        'id': 'c1',
        'server_id': 's1',
        'name': 'general',
        'topic': '默认频道',
        'channel_type': 'text',
        'position': 0,
      });
      expect(c.name, 'general');
      expect(c.channelType, 'text');
    });

    test('服务器字段', () {
      final s = ChatServer.fromJson({
        'id': 's1',
        'name': '我的服务器',
        'owner_id': 'u1',
        'is_public': false,
      });
      expect(s.id, 's1');
      expect(s.isPublic, isFalse);
    });
  });
}
