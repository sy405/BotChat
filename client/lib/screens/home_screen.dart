import 'package:file_selector/file_selector.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:provider/provider.dart';

import '../core/ws_client.dart';
import '../models/models.dart';
import '../services/app_state.dart';
import '../widgets/avatar.dart';
import '../widgets/composer.dart';
import '../widgets/message_bubble.dart';
import 'servers_screen.dart';

/// 聊天主界面：频道列表 + 消息流 + 输入框
class HomeScreen extends StatefulWidget {
  const HomeScreen({super.key});

  @override
  State<HomeScreen> createState() => _HomeScreenState();
}

class _HomeScreenState extends State<HomeScreen> {
  final _scroll = ScrollController();
  final _scaffoldKey = GlobalKey<ScaffoldState>();
  int _lastCount = 0;
  int _tabIndex = 0;

  @override
  void initState() {
    super.initState();
    _scroll.addListener(_onScroll);
  }

  void _onScroll() {
    if (_scroll.hasClients && _scroll.position.pixels < 40) {
      context.read<AppState>().loadOlder();
    }
  }

  @override
  void dispose() {
    _scroll.dispose();
    super.dispose();
  }

  void _autoScrollIfNeeded() {
    final app = context.read<AppState>();
    final count = app.messages.length;
    if (count == _lastCount) return;
    final grew = count > _lastCount;
    _lastCount = count;
    if (!grew || !_scroll.hasClients) return;
    final pos = _scroll.position;
    final nearBottom = pos.maxScrollExtent - pos.pixels < 220;
    if (nearBottom) {
      WidgetsBinding.instance.addPostFrameCallback((_) {
        if (!_scroll.hasClients) return;
        _scroll.animateTo(
          _scroll.position.maxScrollExtent,
          duration: const Duration(milliseconds: 220),
          curve: Curves.easeOut,
        );
      });
    }
  }

  @override
  Widget build(BuildContext context) {
    final app = context.watch<AppState>();
    final theme = Theme.of(context);

    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (mounted) _autoScrollIfNeeded();
    });

    if (!app.loggedIn) {
      return Scaffold(
        appBar: AppBar(title: const Text('未登录')),
        body: Center(
          child: Column(
            mainAxisSize: MainAxisSize.min,
            children: [
              const Text('会话已失效'),
              const SizedBox(height: 12),
              FilledButton(
                onPressed: () => Navigator.pushReplacement(
                  context,
                  MaterialPageRoute(builder: (_) => const ServersScreen()),
                ),
                child: const Text('返回服务器列表'),
              ),
            ],
          ),
        ),
      );
    }

    final wide = MediaQuery.sizeOf(context).width >= 900;
    final chat = _ChatArea(scroll: _scroll, lastCount: () => _lastCount);

    return Scaffold(
      key: _scaffoldKey,
      appBar: AppBar(
        titleSpacing: wide ? 16 : 0,
        title: Row(
          children: [
            if (!wide)
              IconButton(
                onPressed: () => _scaffoldKey.currentState?.openDrawer(),
                icon: const Icon(Icons.menu_rounded),
                tooltip: '频道',
              ),
            Flexible(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                mainAxisSize: MainAxisSize.min,
                children: [
                  Text(
                    app.activeChannel == null
                        ? (app.activeServer?.name ?? 'Bot Chat')
                        : '# ${app.activeChannel!.name}',
                    style: const TextStyle(fontSize: 16, fontWeight: FontWeight.w600),
                    overflow: TextOverflow.ellipsis,
                  ),
                  if (app.activeServer != null)
                    Text(
                      app.activeServer!.name,
                      style: TextStyle(
                          fontSize: 11, color: theme.colorScheme.onSurfaceVariant),
                      overflow: TextOverflow.ellipsis,
                    ),
                ],
              ),
            ),
          ],
        ),
        actions: [
          _StatusDot(status: app.wsStatus, online: app.online),
          PopupMenuButton<String>(
            icon: const Icon(Icons.more_vert),
            onSelected: (v) => _onMenu(v, app),
            itemBuilder: (_) => [
              const PopupMenuItem(value: 'new_channel', child: Text('创建频道')),
              const PopupMenuItem(value: 'invite', child: Text('生成邀请码')),
              const PopupMenuItem(value: 'join', child: Text('用邀请码加入服务器')),
              const PopupMenuDivider(),
              const PopupMenuItem(value: 'profile', child: Text('编辑资料')),
              const PopupMenuItem(value: 'devices', child: Text('我的设备')),
              const PopupMenuItem(value: 'members', child: Text('成员管理')),
              // 独立实例架构：每个实例只有一个服务器；只有旧的多 Server 库才显示切换
              if (app.guilds.length > 1)
                const PopupMenuItem(value: 'switch', child: Text('切换服务器')),
              const PopupMenuItem(value: 'logout', child: Text('退出登录')),
            ],
          ),
        ],
      ),
      drawer: wide ? null : Drawer(child: _ChannelPanel(app: app)),
      body: IndexedStack(
        index: _tabIndex,
        children: [
          wide
              ? Row(
                  children: [
                    SizedBox(width: 280, child: _ChannelPanel(app: app)),
                    const VerticalDivider(width: 1),
                    Expanded(child: chat),
                  ],
                )
              : chat,
          _AdminPanel(app: app, onClose: () => setState(() => _tabIndex = 0)),
          _ProfilePanel(app: app),
        ],
      ),
      bottomNavigationBar: Column(
        mainAxisSize: MainAxisSize.min,
        children: [
          if (_tabIndex == 0 && app.activeChannel != null)
            Composer(
              enabled: app.loggedIn,
              onSend: (text) => app.sendMessage(text),
              onAttach: () => _attachFile(context, app),
              hint: app.wsStatus == WsStatus.connected
                  ? '发送消息…'
                  : '实时通道重连中，将改用 HTTP 发送…',
            ),
          NavigationBar(
            selectedIndex: _tabIndex,
            onDestinationSelected: (i) => setState(() => _tabIndex = i),
            destinations: const [
              NavigationDestination(
                  icon: Icon(Icons.chat_bubble_outline), label: '聊天'),
              NavigationDestination(
                  icon: Icon(Icons.group_outlined), label: '管理'),
              NavigationDestination(
                  icon: Icon(Icons.person_outline), label: '我的'),
            ],
          ),
        ],
      ),
    );
  }

  Future<void> _attachFile(BuildContext context, AppState app) async {
    const typeGroup = XTypeGroup(label: 'files', extensions: ['jpg', 'png', 'gif', 'mp4', 'pdf', 'txt', 'zip']);
    final XFile? f = await openFile(acceptedTypeGroups: [typeGroup]);
    if (f == null) return;
    try {
      final bytes = await f.readAsBytes();
      await app.uploadAttachment(f.name, bytes);
      if (context.mounted) {
        ScaffoldMessenger.of(context)
            .showSnackBar(SnackBar(content: Text('已上传 ${f.name}')));
      }
    } catch (e) {
      if (context.mounted) {
        ScaffoldMessenger.of(context)
            .showSnackBar(SnackBar(content: Text('上传失败：$e')));
      }
    }
  }

  Future<void> _onMenu(String v, AppState app) async {
    switch (v) {
      case 'new_channel':
        await _promptText('创建频道', '频道名称', '例如：闲聊', (t) => app.createChannel(t));
      case 'invite':
        try {
          final code = await app.createInvite();
          if (!mounted) return;
          await showDialog<void>(
            context: context,
            builder: (ctx) => AlertDialog(
              title: const Text('邀请码'),
              content: Column(
                mainAxisSize: MainAxisSize.min,
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  SelectableText(code,
                      style: const TextStyle(
                          fontSize: 20, fontWeight: FontWeight.w700)),
                  const SizedBox(height: 10),
                  const Text('对方在「用邀请码加入服务器」里粘贴此码即可加入。'),
                ],
              ),
              actions: [
                TextButton(
                  onPressed: () async {
                    await Clipboard.setData(ClipboardData(text: code));
                    if (ctx.mounted) Navigator.pop(ctx);
                  },
                  child: const Text('复制'),
                ),
                FilledButton(
                    onPressed: () => Navigator.pop(ctx), child: const Text('关闭')),
              ],
            ),
          );
        } catch (e) {
          _toast('生成邀请码失败：$e');
        }
      case 'join':
        await _promptText('加入服务器', '邀请码', '粘贴邀请码', (t) => app.joinByInvite(t));
      case 'profile':
        await _showProfileDialog(app);
      case 'devices':
        await _showDevicesDialog(app);
      case 'members':
        await _showMembersDialog(app);
      case 'switch':
        if (!mounted) return;
        await Navigator.pushReplacement(
            context, MaterialPageRoute(builder: (_) => const ServersScreen()));
      case 'logout':
        await app.logout();
        if (!mounted) return;
        await Navigator.pushReplacement(
            context, MaterialPageRoute(builder: (_) => const ServersScreen()));
    }
  }

  Future<void> _showMembersDialog(AppState app) async {
    if (app.activeServer == null) return;
    final meId = app.me?.id;

    Future<List<dynamic>> reload() async {
      try {
        return await app.listMembers();
      } catch (_) {
        return [];
      }
    }

    var members = await reload();
    if (!mounted) return;

    String myRole = 'member';
    for (final m in members) {
      if (m['user_id'] == meId) {
        myRole = (m['role'] as String?) ?? 'member';
        break;
      }
    }
    final isOwner = myRole == 'owner';
    final isAdmin = myRole == 'admin' || isOwner;

    const roleLabel = {
      'owner': '所有者',
      'admin': '管理员',
      'member': '成员',
    };

    await showDialog<void>(
      context: context,
      builder: (ctx) => StatefulBuilder(
        builder: (ctx, setState) => AlertDialog(
          title: const Text('成员管理'),
          content: SizedBox(
            width: 460,
            child: members.isEmpty
                ? const Padding(
                    padding: EdgeInsets.all(16), child: Text('暂无成员'))
                : ListView(
                    shrinkWrap: true,
                    children: [
                      for (final m in members)
                        ListTile(
                          dense: true,
                          leading: CircleAvatar(
                            radius: 16,
                            child: Text(((m['display_name'] as String?) ??
                                        m['username'] as String? ??
                                        '?')
                                    .substring(0, 1)
                                    .toUpperCase()),
                          ),
                          title: Text(
                              '${m['display_name'] ?? m['username']}${m['is_active'] == false ? '（已停用）' : ''}'),
                          subtitle: Text(
                              '${m['member_code'] ?? ''} · ${roleLabel[m['role']] ?? m['role']}'),
                          trailing: Row(
                            mainAxisSize: MainAxisSize.min,
                            children: [
                              if (m['user_id'] != meId)
                                IconButton(
                                  tooltip: '私聊',
                                  icon: const Icon(Icons.chat_bubble_outline),
                                  onPressed: () async {
                                    Navigator.pop(ctx);
                                    await app.openDm(m['user_id'] as String);
                                  },
                                ),
                              if (isAdmin &&
                                  m['user_id'] != meId &&
                                  m['role'] != 'owner') ...[
                                if (isOwner) ...[
                                  IconButton(
                                    tooltip: m['role'] == 'admin'
                                        ? '取消管理员'
                                        : '设为管理员',
                                    icon: Icon(m['role'] == 'admin'
                                        ? Icons.admin_panel_settings
                                        : Icons.person_add_alt_1),
                                    onPressed: () async {
                                      await app.updateMember(
                                        m['user_id'] as String,
                                        role: m['role'] == 'admin'
                                            ? 'member'
                                            : 'admin',
                                      );
                                      members = await reload();
                                      setState(() {});
                                    },
                                  ),
                                  IconButton(
                                    tooltip: '转移所有权',
                                    icon: const Icon(Icons.swap_horiz),
                                    onPressed: () async {
                                      await app.transferOwnership(
                                          m['user_id'] as String);
                                      members = await reload();
                                      setState(() {});
                                    },
                                  ),
                                ],
                                IconButton(
                                  tooltip: '踢出',
                                  icon: const Icon(Icons.person_remove),
                                  onPressed: () async {
                                    await app.kickMember(
                                        m['user_id'] as String);
                                    members = await reload();
                                    setState(() {});
                                  },
                                ),
                              ],
                            ],
                          ),
                        ),
                    ],
                  ),
          ),
          actions: [
            TextButton(
                onPressed: () => Navigator.pop(ctx), child: const Text('关闭')),
          ],
        ),
      ),
    );
  }

  Future<void> _showDevicesDialog(AppState app) async {
    Future<List<dynamic>> reload() async {
      try {
        return await app.listDevices();
      } catch (_) {
        return [];
      }
    }

    var devices = await reload();
    if (!mounted) return;

    await showDialog<void>(
      context: context,
      builder: (ctx) => StatefulBuilder(
        builder: (ctx, setState) => AlertDialog(
          title: const Text('我的设备'),
          content: SizedBox(
            width: 420,
            child: devices.isEmpty
                ? const Padding(
                    padding: EdgeInsets.all(16),
                    child: Text('暂无设备记录'),
                  )
                : ListView(
                    shrinkWrap: true,
                    children: [
                      for (final d in devices)
                        ListTile(
                          leading: Icon(
                            d['is_active'] == true
                                ? Icons.devices
                                : Icons.phonelink_lock,
                          ),
                          title: Text(d['device_name'] as String? ?? '未知设备'),
                          subtitle:
                              Text(d['is_active'] == true ? '已授权' : '待确认'),
                          trailing: Row(
                            mainAxisSize: MainAxisSize.min,
                            children: [
                              if (d['is_active'] != true)
                                IconButton(
                                  tooltip: '确认授权',
                                  icon: const Icon(Icons.check_circle_outline),
                                  onPressed: () async {
                                    await app.activateDevice(
                                        d['device_id'] as String);
                                    devices = await reload();
                                    setState(() {});
                                  },
                                ),
                              IconButton(
                                tooltip: '移除',
                                icon: const Icon(Icons.delete_outline),
                                onPressed: () async {
                                  await app.removeDevice(
                                      d['device_id'] as String);
                                  devices = await reload();
                                  setState(() {});
                                },
                              ),
                            ],
                          ),
                        ),
                    ],
                  ),
          ),
          actions: [
            TextButton(
                onPressed: () => Navigator.pop(ctx), child: const Text('关闭')),
          ],
        ),
      ),
    );
  }

  Future<void> _showProfileDialog(AppState app) async {
    final nameCtrl = TextEditingController(text: app.me?.displayName ?? '');
    final avatarCtrl = TextEditingController(text: app.me?.avatarUrl ?? '');
    String? err;
    bool saving = false;

    await showDialog<void>(
      context: context,
      builder: (ctx) => StatefulBuilder(
        builder: (ctx, setState) => AlertDialog(
          title: const Text('编辑资料'),
          content: Column(
            mainAxisSize: MainAxisSize.min,
            children: [
              TextField(
                controller: nameCtrl,
                decoration: const InputDecoration(
                  labelText: '昵称',
                  hintText: '显示给别人看的名字',
                ),
              ),
              const SizedBox(height: 12),
              TextField(
                controller: avatarCtrl,
                decoration: const InputDecoration(
                  labelText: '头像 URL',
                  hintText: 'https://…（可留空）',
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
                onPressed: saving ? null : () => Navigator.pop(ctx),
                child: const Text('取消')),
            FilledButton(
              onPressed: saving
                  ? null
                  : () async {
                      setState(() {
                        saving = true;
                        err = null;
                      });
                      try {
                        await app.updateProfile(
                          displayName: nameCtrl.text.trim().isEmpty
                              ? ''
                              : nameCtrl.text.trim(),
                          avatarUrl: avatarCtrl.text.trim().isEmpty
                              ? ''
                              : avatarCtrl.text.trim(),
                        );
                        if (ctx.mounted) Navigator.pop(ctx);
                      } catch (e) {
                        setState(() {
                          err = '$e';
                          saving = false;
                        });
                      }
                    },
              child: saving
                  ? const SizedBox(
                      width: 18,
                      height: 18,
                      child: CircularProgressIndicator(strokeWidth: 2))
                  : const Text('保存'),
            ),
          ],
        ),
      ),
    );
  }

  Future<void> _promptText(String title, String label, String hint,
      Future<void> Function(String) action) async {
    final ctrl = TextEditingController();
    final ok = await showDialog<bool>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: Text(title),
        content: TextField(
          controller: ctrl,
          autofocus: true,
          decoration: InputDecoration(labelText: label, hintText: hint),
        ),
        actions: [
          TextButton(
              onPressed: () => Navigator.pop(ctx, false), child: const Text('取消')),
          FilledButton(
              onPressed: () => Navigator.pop(ctx, true), child: const Text('确定')),
        ],
      ),
    );
    if (ok != true) return;
    final text = ctrl.text.trim();
    if (text.isEmpty) return;
    try {
      await action(text);
    } catch (e) {
      _toast('$e');
    }
  }

  void _toast(String msg) {
    if (!mounted) return;
    ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(msg)));
  }
}

class _ChatArea extends StatelessWidget {
  const _ChatArea({required this.scroll, required this.lastCount});
  final ScrollController scroll;
  final int Function() lastCount;

  @override
  Widget build(BuildContext context) {
    final app = context.watch<AppState>();
    final theme = Theme.of(context);

    if (app.activeChannel == null) {
      return Center(
        child: Padding(
          padding: const EdgeInsets.all(32),
          child: Column(
            mainAxisSize: MainAxisSize.min,
            children: [
              Icon(Icons.tag_rounded,
                  size: 48, color: theme.colorScheme.onSurfaceVariant),
              const SizedBox(height: 12),
              Text(app.channels.isEmpty ? '这个服务器还没有频道' : '选择一个频道开始聊天',
                  style: theme.textTheme.titleMedium),
              const SizedBox(height: 6),
              Text('右下角菜单可以创建频道或生成邀请码',
                  style: theme.textTheme.bodySmall
                      ?.copyWith(color: theme.colorScheme.onSurfaceVariant)),
            ],
          ),
        ),
      );
    }

    return Column(
      children: [
        if (app.wsStatus != WsStatus.connected)
          Material(
            color: theme.colorScheme.tertiaryContainer,
            child: InkWell(
              onTap: app.reconnect,
              child: Padding(
                padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 8),
                child: Row(
                  children: [
                    SizedBox(
                      width: 14,
                      height: 14,
                      child: CircularProgressIndicator(
                        strokeWidth: 2,
                        color: theme.colorScheme.onTertiaryContainer,
                      ),
                    ),
                    const SizedBox(width: 10),
                    Expanded(
                      child: Text(
                        app.wsStatus == WsStatus.reconnecting
                            ? '实时连接断开，正在重连…（点击立即重试）'
                            : '正在连接实时通道…',
                        style: TextStyle(
                            fontSize: 12,
                            color: theme.colorScheme.onTertiaryContainer),
                      ),
                    ),
                  ],
                ),
              ),
            ),
          ),
        Expanded(
          child: app.messages.isEmpty
              ? Center(
                  child: Text('还没有消息，说点什么吧',
                      style: theme.textTheme.bodyMedium?.copyWith(
                          color: theme.colorScheme.onSurfaceVariant)),
                )
              : ListView.builder(
                  controller: scroll,
                  padding: const EdgeInsets.symmetric(vertical: 12),
                  itemCount: app.messages.length,
                  itemBuilder: (context, i) {
                    final m = app.messages[i];
                    final mine = m.authorId == app.me?.id;
                    return MessageBubble(
                      message: m,
                      isMine: mine,
                      onLongPress: mine
                          ? () => _showMessageActions(context, app, m)
                          : null,
                    );
                  },
                ),
        ),
      ],
    );
  }

  Future<void> _showMessageActions(
      BuildContext context, AppState app, Message m) async {
    final action = await showModalBottomSheet<String>(
      context: context,
      builder: (ctx) => SafeArea(
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            ListTile(
              leading: const Icon(Icons.edit_outlined),
              title: const Text('编辑'),
              onTap: () => Navigator.pop(ctx, 'edit'),
            ),
            ListTile(
              leading: const Icon(Icons.delete_outline),
              title: const Text('撤回这条消息'),
              onTap: () => Navigator.pop(ctx, 'delete'),
            ),
            ListTile(
              leading: const Icon(Icons.close),
              title: const Text('取消'),
              onTap: () => Navigator.pop(ctx),
            ),
          ],
        ),
      ),
    );
    if (action == 'delete') {
      await app.deleteMessage(m);
    } else if (action == 'edit') {
      await _editMessage(context, app, m);
    }
  }

  Future<void> _editMessage(
      BuildContext context, AppState app, Message m) async {
    final ctrl = TextEditingController(text: m.content);
    final result = await showDialog<String>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: const Text('编辑消息'),
        content: TextField(controller: ctrl, maxLines: 4, autofocus: true),
        actions: [
          TextButton(
              onPressed: () => Navigator.pop(ctx), child: const Text('取消')),
          FilledButton(
            onPressed: () => Navigator.pop(ctx, ctrl.text.trim()),
            child: const Text('保存'),
          ),
        ],
      ),
    );
    if (result != null && result.isNotEmpty && result != m.content) {
      await app.editMessage(m, result);
    }
  }
}

class _StatusDot extends StatelessWidget {
  const _StatusDot({required this.status, required this.online});
  final WsStatus status;
  final int online;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final connected = status == WsStatus.connected;
    final color = connected
        ? Colors.green
        : (status == WsStatus.reconnecting ? Colors.orange : Colors.grey);
    return Padding(
      padding: const EdgeInsets.symmetric(horizontal: 8),
      child: Row(
        children: [
          Container(
            width: 8,
            height: 8,
            decoration: BoxDecoration(color: color, shape: BoxShape.circle),
          ),
          const SizedBox(width: 5),
          Text(
            connected ? '$online 在线' : (status == WsStatus.reconnecting ? '重连中' : '离线'),
            style: TextStyle(
                fontSize: 11, color: theme.colorScheme.onSurfaceVariant),
          ),
        ],
      ),
    );
  }
}

class _ChannelPanel extends StatelessWidget {
  const _ChannelPanel({required this.app});
  final AppState app;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    return Container(
      color: theme.colorScheme.surface,
      child: Column(
        children: [
          Container(
            padding: const EdgeInsets.fromLTRB(16, 18, 12, 12),
            child: Row(
              children: [
                Avatar(
                  name: app.me?.name ?? '',
                  avatarUrl: app.me?.avatarUrl,
                  radius: 20,
                ),
                const SizedBox(width: 10),
                Expanded(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(app.me?.name ?? '',
                          style: const TextStyle(fontWeight: FontWeight.w600)),
                      Text(
                        app.current?.baseUrl ?? '',
                        style: theme.textTheme.labelSmall?.copyWith(
                            color: theme.colorScheme.onSurfaceVariant),
                        overflow: TextOverflow.ellipsis,
                      ),
                    ],
                  ),
                ),
              ],
            ),
          ),
          const Divider(height: 1),
          Expanded(
            child: ListView(
              children: [
                for (final r in app.guilds) ...[
                  Padding(
                    padding: const EdgeInsets.fromLTRB(16, 14, 16, 6),
                    child: Row(
                      children: [
                        Icon(Icons.dns_rounded,
                            size: 15, color: theme.colorScheme.primary),
                        const SizedBox(width: 6),
                        Expanded(
                          child: Text(
                            r.name,
                            style: theme.textTheme.labelLarge?.copyWith(
                              fontWeight: FontWeight.w700,
                              color: r.id == app.activeServer?.id
                                  ? theme.colorScheme.primary
                                  : theme.colorScheme.onSurfaceVariant,
                            ),
                            overflow: TextOverflow.ellipsis,
                          ),
                        ),
                        if (r.id == app.activeServer?.id)
                          Icon(Icons.check_circle,
                              size: 15, color: theme.colorScheme.primary),
                      ],
                    ),
                  ),
                  if (r.id == app.activeServer?.id)
                    for (final c in app.channels)
                      Padding(
                        padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 2),
                        child: ListTile(
                          dense: true,
                          shape: RoundedRectangleBorder(
                              borderRadius: BorderRadius.circular(10)),
                          selected: c.id == app.activeChannel?.id,
                          selectedTileColor:
                              theme.colorScheme.primary.withValues(alpha: 0.12),
                          leading: const Icon(Icons.tag_rounded, size: 18),
                          title: Text('# ${c.name}',
                              style: const TextStyle(fontSize: 14)),
                          onTap: () async {
                            await app.selectChannel(c);
                            if (Scaffold.maybeOf(context)?.isDrawerOpen ?? false) {
                              Navigator.pop(context);
                            }
                          },
                        ),
                      )
                  else
                    Padding(
                      padding: const EdgeInsets.only(left: 40, bottom: 6),
                      child: TextButton(
                        style: TextButton.styleFrom(
                            padding: EdgeInsets.zero,
                            minimumSize: const Size(0, 28),
                            tapTargetSize: MaterialTapTargetSize.shrinkWrap),
                        onPressed: () => app.selectServer(r),
                        child: const Text('切换到此服务器',
                            style: TextStyle(fontSize: 12)),
                      ),
                    ),
                ],
              ],
            ),
          ),
        ],
      ),
    );
  }
}

class _AdminPanel extends StatefulWidget {
  const _AdminPanel({required this.app, this.onClose});
  final AppState app;
  final VoidCallback? onClose;

  @override
  State<_AdminPanel> createState() => _AdminPanelState();
}

class _AdminPanelState extends State<_AdminPanel> {
  List<dynamic> _members = [];
  String? _err;

  @override
  void initState() {
    super.initState();
    _reload();
  }

  Future<void> _reload() async {
    try {
      final m = await widget.app.listMembers();
      if (mounted) setState(() => _members = m);
    } catch (e) {
      if (mounted) setState(() => _err = '$e');
    }
  }

  @override
  Widget build(BuildContext context) {
    final app = widget.app;
    final meId = app.me?.id;
    String myRole = 'member';
    for (final m in _members) {
      if (m['user_id'] == meId) {
        myRole = (m['role'] as String?) ?? 'member';
        break;
      }
    }
    final isOwner = myRole == 'owner';
    final isAdmin = myRole == 'admin' || isOwner;
    const roleLabel = {'owner': '所有者', 'admin': '管理员', 'member': '成员'};

    return Scaffold(
      appBar: AppBar(title: const Text('成员管理')),
      body: _err != null
          ? Center(child: Text(_err!))
          : RefreshIndicator(
              onRefresh: _reload,
              child: ListView(
                children: [
                  for (final m in _members)
                    ListTile(
                      leading: CircleAvatar(
                        child: Text(((m['display_name'] as String?) ??
                                    m['username'] as String? ??
                                    '?')
                                .substring(0, 1)
                                .toUpperCase()),
                      ),
                      title: Text(
                          '${m['display_name'] ?? m['username']}${m['is_active'] == false ? '（已停用）' : ''}'),
                      subtitle: Text(
                          '${m['member_code'] ?? ''} · ${roleLabel[m['role']] ?? m['role']}'),
                      trailing: (isAdmin &&
                              m['user_id'] != meId &&
                              m['role'] != 'owner')
                          ? Row(
                              mainAxisSize: MainAxisSize.min,
                              children: [
                                if (isOwner)
                                  IconButton(
                                    tooltip: m['role'] == 'admin'
                                        ? '取消管理员'
                                        : '设为管理员',
                                    icon: Icon(m['role'] == 'admin'
                                        ? Icons.admin_panel_settings
                                        : Icons.person_add_alt_1),
                                    onPressed: () async {
                                      await app.updateMember(
                                        m['user_id'] as String,
                                        role: m['role'] == 'admin'
                                            ? 'member'
                                            : 'admin',
                                      );
                                      await _reload();
                                    },
                                  ),
                                IconButton(
                                  tooltip: '踢出',
                                  icon: const Icon(Icons.person_remove),
                                  onPressed: () async {
                                    await app.kickMember(
                                        m['user_id'] as String);
                                    await _reload();
                                  },
                                ),
                              ],
                            )
                          : null,
                    ),
                ],
              ),
            ),
    );
  }
}

class _ProfilePanel extends StatefulWidget {
  const _ProfilePanel({required this.app});
  final AppState app;

  @override
  State<_ProfilePanel> createState() => _ProfilePanelState();
}

class _ProfilePanelState extends State<_ProfilePanel> {
  List<dynamic> _devices = [];

  @override
  void initState() {
    super.initState();
    _reload();
  }

  Future<void> _reload() async {
    try {
      final d = await widget.app.listDevices();
      if (mounted) setState(() => _devices = d);
    } catch (_) {}
  }

  @override
  Widget build(BuildContext context) {
    final app = widget.app;
    return Scaffold(
      appBar: AppBar(title: const Text('我的')),
      body: ListView(
        children: [
          ListTile(
            leading: Avatar(
                name: app.me?.name ?? '',
                avatarUrl: app.me?.avatarUrl,
                radius: 24),
            title: Text(app.me?.name ?? ''),
            subtitle: Text('@${app.me?.username ?? ''}'),
          ),
          const Divider(),
          const Padding(
            padding: EdgeInsets.fromLTRB(16, 12, 16, 4),
            child: Text('我的设备', style: TextStyle(fontWeight: FontWeight.w600)),
          ),
          for (final d in _devices)
            ListTile(
              leading: Icon(
                  d['is_active'] == true ? Icons.devices : Icons.phonelink_lock),
              title: Text(d['device_name'] as String? ?? '未知设备'),
              subtitle: Text(d['is_active'] == true ? '已授权' : '待确认'),
              trailing: d['is_active'] != true
                  ? TextButton(
                      onPressed: () async {
                        await app.activateDevice(d['device_id'] as String);
                        await _reload();
                      },
                      child: const Text('确认授权'),
                    )
                  : null,
            ),
          const Divider(),
          ListTile(
            leading: const Icon(Icons.logout),
            title: const Text('退出登录'),
            onTap: () async {
              await app.logout();
              if (mounted) {
                Navigator.pushReplacement(
                  context,
                  MaterialPageRoute(builder: (_) => const ServersScreen()),
                );
              }
            },
          ),
        ],
      ),
    );
  }
}
