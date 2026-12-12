import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../core/api_client.dart';
import '../core/storage.dart';
import '../services/app_state.dart';
import 'login_screen.dart';

/// 服务器列表：管理多个自托管服务器，点击进入登录/聊天
class ServersScreen extends StatelessWidget {
  const ServersScreen({super.key});

  @override
  Widget build(BuildContext context) {
    final app = context.watch<AppState>();
    final theme = Theme.of(context);

    return Scaffold(
      body: SafeArea(
        child: Center(
          child: ConstrainedBox(
            constraints: const BoxConstraints(maxWidth: 720),
            child: CustomScrollView(
              slivers: [
                SliverToBoxAdapter(
                  child: Padding(
                    padding: const EdgeInsets.fromLTRB(20, 28, 20, 8),
                    child: Row(
                      children: [
                        Container(
                          width: 46,
                          height: 46,
                          decoration: BoxDecoration(
                            color: theme.colorScheme.primary,
                            borderRadius: BorderRadius.circular(14),
                          ),
                          child: const Icon(Icons.forum_rounded,
                              color: Colors.white, size: 26),
                        ),
                        const SizedBox(width: 14),
                        Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            Text('Bot Chat',
                                style: theme.textTheme.headlineSmall
                                    ?.copyWith(fontWeight: FontWeight.w700)),
                            Text('自托管 · 你自己的服务器',
                                style: theme.textTheme.bodySmall?.copyWith(
                                    color: theme.colorScheme.onSurfaceVariant)),
                          ],
                        ),
                      ],
                    ),
                  ),
                ),
                SliverToBoxAdapter(
                  child: Padding(
                    padding: const EdgeInsets.fromLTRB(20, 20, 20, 10),
                    child: Text('我的服务器',
                        style: theme.textTheme.titleMedium
                            ?.copyWith(fontWeight: FontWeight.w600)),
                  ),
                ),
                if (app.savedServers.isEmpty)
                  SliverToBoxAdapter(child: _EmptyHint(theme: theme))
                else
                  SliverList.separated(
                    itemCount: app.savedServers.length,
                    separatorBuilder: (_, __) => const SizedBox(height: 10),
                    itemBuilder: (context, i) {
                      final s = app.savedServers[i];
                      return Padding(
                        padding: const EdgeInsets.symmetric(horizontal: 20),
                        child: _ServerTile(server: s),
                      );
                    },
                  ),
                SliverToBoxAdapter(
                  child: Padding(
                    padding: const EdgeInsets.fromLTRB(20, 18, 20, 40),
                    child: FilledButton.icon(
                      onPressed: () => _showAddDialog(context),
                      icon: const Icon(Icons.add_rounded),
                      label: const Text('添加服务器'),
                    ),
                  ),
                ),
              ],
            ),
          ),
        ),
      ),
    );
  }

  Future<void> _showAddDialog(BuildContext context) async {
    final urlCtrl = TextEditingController(text: 'http://');
    final nameCtrl = TextEditingController();
    final app = context.read<AppState>();
    String? err;
    bool loading = false;

    await showDialog<void>(
      context: context,
      builder: (ctx) => StatefulBuilder(
        builder: (ctx, setState) => AlertDialog(
          title: const Text('添加服务器'),
          content: Column(
            mainAxisSize: MainAxisSize.min,
            children: [
              TextField(
                controller: urlCtrl,
                autofocus: true,
                keyboardType: TextInputType.url,
                decoration: const InputDecoration(
                  labelText: '服务器地址',
                  hintText: 'http://127.0.0.1:8765',
                ),
              ),
              const SizedBox(height: 12),
              TextField(
                controller: nameCtrl,
                decoration: const InputDecoration(
                  labelText: '备注名（可选）',
                  hintText: '我的服务器',
                ),
              ),
              if (err != null) ...[
                const SizedBox(height: 12),
                Text(err!,
                    style: TextStyle(color: Theme.of(ctx).colorScheme.error)),
              ],
            ],
          ),
          actions: [
            TextButton(
                onPressed: loading ? null : () => Navigator.pop(ctx),
                child: const Text('取消')),
            FilledButton(
              onPressed: loading
                  ? null
                  : () async {
                      setState(() {
                        loading = true;
                        err = null;
                      });
                      try {
                        final s = await app.addServer(urlCtrl.text,
                            name: nameCtrl.text);
                        // 进入登录/注册页前必须设置为当前会话，否则注册/登录会空指针
                        await app.openServer(s, silent: true);
                        if (ctx.mounted) Navigator.pop(ctx);
                        if (context.mounted) {
                          await Navigator.push(
                            context,
                            MaterialPageRoute(
                                builder: (_) => LoginScreen(server: s)),
                          );
                        }
                      } catch (e) {
                        setState(() {
                          err = e is ApiException ? e.message : '$e';
                          loading = false;
                        });
                      }
                    },
              child: loading
                  ? const SizedBox(
                      width: 18,
                      height: 18,
                      child: CircularProgressIndicator(strokeWidth: 2))
                  : const Text('连接'),
            ),
          ],
        ),
      ),
    );
  }
}

class _ServerTile extends StatelessWidget {
  const _ServerTile({required this.server});
  final SavedServer server;

  @override
  Widget build(BuildContext context) {
    final app = context.read<AppState>();
    final theme = Theme.of(context);
    return Card(
      color: theme.colorScheme.surfaceContainerHighest.withValues(alpha: 0.5),
      child: ListTile(
        contentPadding: const EdgeInsets.symmetric(horizontal: 16, vertical: 8),
        leading: CircleAvatar(
          backgroundColor: theme.colorScheme.primaryContainer,
          child: Text(
            _initials(server.name),
            style: TextStyle(
                color: theme.colorScheme.onPrimaryContainer,
                fontWeight: FontWeight.w700),
          ),
        ),
        title: Text(server.name, style: const TextStyle(fontWeight: FontWeight.w600)),
        subtitle: Text(
          server.hasSession
              ? '${server.username ?? "已登录"} · ${server.baseUrl}'
              : server.baseUrl,
          maxLines: 1,
          overflow: TextOverflow.ellipsis,
        ),
        trailing: PopupMenuButton<String>(
          onSelected: (v) async {
            if (v == 'remove') {
              await app.removeServer(server);
            }
          },
          itemBuilder: (_) => const [
            PopupMenuItem(value: 'remove', child: Text('移除')),
          ],
        ),
        onTap: () async {
          await app.openServer(server);
          if (context.mounted) {
            await Navigator.push(
              context,
              MaterialPageRoute(builder: (_) => LoginScreen(server: server)),
            );
          }
        },
      ),
    );
  }

  String _initials(String s) {
    final t = s.trim();
    if (t.isEmpty) return '?';
    return t.substring(0, 1).toUpperCase();
  }
}

class _EmptyHint extends StatelessWidget {
  const _EmptyHint({required this.theme});
  final ThemeData theme;

  @override
  Widget build(BuildContext context) {
    return Padding(
      padding: const EdgeInsets.symmetric(horizontal: 20, vertical: 24),
      child: DottedBox(
        child: Column(
          children: [
            Icon(Icons.dns_outlined,
                size: 44, color: theme.colorScheme.onSurfaceVariant),
            const SizedBox(height: 12),
            Text('还没有服务器', style: theme.textTheme.titleMedium),
            const SizedBox(height: 6),
            Text(
              '输入你自己或朋友搭建的 Bot Chat 服务端地址\n例如 http://127.0.0.1:8765',
              textAlign: TextAlign.center,
              style: theme.textTheme.bodySmall
                  ?.copyWith(color: theme.colorScheme.onSurfaceVariant),
            ),
          ],
        ),
      ),
    );
  }
}

/// 简单虚线框容器
class DottedBox extends StatelessWidget {
  const DottedBox({super.key, required this.child});
  final Widget child;

  @override
  Widget build(BuildContext context) {
    final c = Theme.of(context).colorScheme.outlineVariant;
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 20, vertical: 28),
      decoration: BoxDecoration(
        borderRadius: BorderRadius.circular(18),
        border: Border.all(color: c),
      ),
      child: child,
    );
  }
}
