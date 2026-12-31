import 'dart:async';
import 'dart:convert';

import 'package:web_socket_channel/io.dart';
import 'package:web_socket_channel/web_socket_channel.dart';

import 'api_client.dart';

enum WsStatus { idle, connecting, connected, reconnecting, closed }

class WsEvent {
  WsEvent(this.type, this.data);
  final String type;
  final Map<String, dynamic> data;
}

/// 单频道实时连接：自动重连（指数退避）+ 心跳保活。
class ChannelSocket {
  ChannelSocket({required this.api, required this.channelId});

  final ApiClient api;
  final String channelId;

  WebSocketChannel? _ch;
  StreamSubscription? _sub;
  Timer? _retryTimer;
  Timer? _pingTimer;
  int _attempt = 0;
  bool _disposed = false;
  bool _manuallyClosed = false;

  final _events = StreamController<WsEvent>.broadcast();
  final _status = StreamController<WsStatus>.broadcast();

  Stream<WsEvent> get events => _events.stream;
  Stream<WsStatus> get statusStream => _status.stream;
  WsStatus _current = WsStatus.idle;
  WsStatus get status => _current;

  void _setStatus(WsStatus s) {
    _current = s;
    if (!_status.isClosed) _status.add(s);
  }

  String get _url {
    return '${api.wsBase}/ws/channel/$channelId';
  }

  void connect() {
    if (_disposed) return;
    _manuallyClosed = false;
    _teardown();
    _setStatus(_attempt == 0 ? WsStatus.connecting : WsStatus.reconnecting);
    try {
      // token 通过 Authorization header 传递，避免出现在 URL 被日志记录
      final ch = IOWebSocketChannel.connect(
        Uri.parse(_url),
        headers: {'Authorization': 'Bearer ${api.token ?? ''}'},
      );
      _ch = ch;
      _sub = ch.stream.listen(
        (raw) {
          _attempt = 0;
          _setStatus(WsStatus.connected);
          _startPing();
          try {
            final data = jsonDecode(raw as String) as Map<String, dynamic>;
            final type = (data['type'] as String?) ?? 'unknown';
            _events.add(WsEvent(type, data));
          } catch (_) {}
        },
        onError: (_) => _scheduleRetry(),
        onDone: _scheduleRetry,
        cancelOnError: true,
      );
    } catch (_) {
      _scheduleRetry();
    }
  }

  void _startPing() {
    _pingTimer?.cancel();
    _pingTimer = Timer.periodic(const Duration(seconds: 25), (_) {
      try {
        _ch?.sink.add(jsonEncode({'type': 'ping'}));
      } catch (_) {}
    });
  }

  void sendMessage(String content, {String? clientMsgId}) {
    _ch?.sink.add(jsonEncode({
      'type': 'message',
      'content': content,
      if (clientMsgId != null) 'client_msg_id': clientMsgId,
    }));
  }

  void _scheduleRetry() {
    if (_disposed || _manuallyClosed) return;
    _pingTimer?.cancel();
    _teardown();
    _setStatus(WsStatus.reconnecting);
    _attempt++;
    final delayMs = (1000 * (1 << (_attempt.clamp(0, 5)))).clamp(1000, 30000);
    _retryTimer?.cancel();
    _retryTimer = Timer(Duration(milliseconds: delayMs), connect);
  }

  void _teardown() {
    _pingTimer?.cancel();
    _sub?.cancel();
    _sub = null;
    try {
      _ch?.sink.close();
    } catch (_) {}
    _ch = null;
  }

  void dispose() {
    _disposed = true;
    _manuallyClosed = true;
    _retryTimer?.cancel();
    _teardown();
    _setStatus(WsStatus.closed);
    _events.close();
    _status.close();
  }
}
