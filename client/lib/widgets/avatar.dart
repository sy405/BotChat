import 'package:flutter/material.dart';

/// 圆形头像：有 avatarUrl 就加载网络图，否则用名字首字母占位；加载失败也回退到首字母。
class Avatar extends StatelessWidget {
  const Avatar({
    super.key,
    required this.name,
    this.avatarUrl,
    this.radius = 18,
  });

  final String name;
  final String? avatarUrl;
  final double radius;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final initial =
        name.trim().isNotEmpty ? name.trim().substring(0, 1).toUpperCase() : '?';

    final fallback = CircleAvatar(
      radius: radius,
      backgroundColor: theme.colorScheme.primaryContainer,
      child: Text(
        initial,
        style: TextStyle(
          color: theme.colorScheme.onPrimaryContainer,
          fontWeight: FontWeight.w700,
          fontSize: radius * 0.8,
        ),
      ),
    );

    if (avatarUrl == null || avatarUrl!.trim().isEmpty) {
      return fallback;
    }

    return ClipOval(
      child: SizedBox(
        width: radius * 2,
        height: radius * 2,
        child: Image.network(
          avatarUrl!,
          fit: BoxFit.cover,
          errorBuilder: (_, __, ___) => fallback,
        ),
      ),
    );
  }
}
