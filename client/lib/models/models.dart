class User {
  User({
    required this.id,
    required this.username,
    this.displayName,
    this.avatarUrl,
    this.accountType = 'user',
  });

  final String id;
  final String username;
  final String? displayName;
  final String? avatarUrl;
  final String accountType;

  String get name => (displayName?.isNotEmpty ?? false) ? displayName! : username;

  factory User.fromJson(Map<String, dynamic> j) => User(
        id: j['id'] as String,
        username: j['username'] as String,
        displayName: j['display_name'] as String?,
        avatarUrl: j['avatar_url'] as String?,
        accountType: (j['account_type'] as String?) ?? 'user',
      );

  Map<String, dynamic> toJson() => {
        'id': id,
        'username': username,
        'display_name': displayName,
        'avatar_url': avatarUrl,
        'account_type': accountType,
      };
}

class ChatServer {
  ChatServer({
    required this.id,
    required this.name,
    this.description,
    required this.ownerId,
    this.isPublic = false,
  });

  final String id;
  final String name;
  final String? description;
  final String ownerId;
  final bool isPublic;

  factory ChatServer.fromJson(Map<String, dynamic> j) => ChatServer(
        id: j['id'] as String,
        name: j['name'] as String,
        description: j['description'] as String?,
        ownerId: j['owner_id'] as String,
        isPublic: (j['is_public'] as bool?) ?? false,
      );
}

class Channel {
  Channel({
    required this.id,
    required this.serverId,
    required this.name,
    this.topic,
    this.position = 0,
    this.channelType = 'text',
  });

  final String id;
  final String serverId;
  final String name;
  final String? topic;
  final int position;
  final String channelType;

  factory Channel.fromJson(Map<String, dynamic> j) => Channel(
        id: j['id'] as String,
        serverId: j['server_id'] as String,
        name: j['name'] as String,
        topic: j['topic'] as String?,
        position: (j['position'] as num?)?.toInt() ?? 0,
        channelType: (j['channel_type'] as String?) ?? 'text',
      );
}

class Message {
  Message({
    required this.id,
    required this.channelId,
    required this.authorId,
    required this.content,
    required this.createdAt,
    this.authorName,
    this.authorCode,
    this.attachmentId,
    this.encrypted = false,
    this.pending = false,
    this.failed = false,
  });

  final String id;
  final String channelId;
  final String authorId;
  final String content;
  final DateTime createdAt;
  final String? authorName;
  final String? authorCode;
  final String? attachmentId;
  final bool encrypted;
  final bool pending;
  final bool failed;

  Message copyWith({String? content, bool? pending, bool? failed}) => Message(
        id: id,
        channelId: channelId,
        authorId: authorId,
        content: content ?? this.content,
        createdAt: createdAt,
        authorName: authorName,
        authorCode: authorCode,
        attachmentId: attachmentId,
        pending: pending ?? this.pending,
        failed: failed ?? this.failed,
      );

  factory Message.fromJson(Map<String, dynamic> j, {String? authorName}) => Message(
        id: j['id'] as String,
        channelId: j['channel_id'] as String,
        authorId: j['author_id'] as String,
        content: j['content'] as String,
        createdAt: DateTime.tryParse((j['created_at'] as String?) ?? '')?.toLocal() ??
            DateTime.now(),
        authorName: authorName ?? j['author_name'] as String?,
        authorCode: j['author_code'] as String?,
        attachmentId: j['attachment_id'] as String?,
        encrypted: j['encrypted'] == true,
      );
}
