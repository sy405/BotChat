import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../services/app_state.dart';
import '../widgets/avatar.dart';
import 'servers_screen.dart';

/// 顶层三页：连接 / 管理 / 我的。
class MainShell extends StatefulWidget {
  const MainShell({super.key});

  @override
  State<MainShell> createState() => _MainShellState();
}

class _MainShellState extends State<MainShell> {
  int _index = 0;

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      body: IndexedStack(
        index: _index,
        children: const [
          ServersScreen(),
          AdminScreen(),
          ProfileScreen(),
        ],
      ),
      bottomNavigationBar: NavigationBar(
        selectedIndex: _index,
        onDestinationSelected: (i) => setState(() => _index = i),
        destinations: const [
          NavigationDestination(icon: Icon(Icons.dns_outlined), label: '连接'),
          NavigationDestination(icon: Icon(Icons.group_outlined), label: '管理'),
          NavigationDestination(icon: Icon(Icons.person_outline), label: '我的'),
        ],
      ),
    );
  }
}

class AdminScreen extends StatefulWidget {
  const AdminScreen({super.key});

  @override
  State<AdminScreen> createState() => _AdminScreenState();
}

class _AdminScreenState extends State<AdminScreen> {
  List<dynamic> _members = [];
  String? _err;

  @override
  void initState() {
    super.initState();
    _reload();
  }

  Future<void> _reload() async {
    final app = context.read<AppState>();
    if (!app.loggedIn) return;
    try {
      final m = await app.listMembers();
      if (mounted) setState(() => _members = m);
    } catch (e) {
      if (mounted) setState(() => _err = '$e');
    }
  }

  @override
  Widget build(BuildContext context) {
    final app = context.watch<AppState>();
    if (!app.loggedIn) {
      return const Scaffold(
        body: Center(child: Text('请先在「连接」页登录服务器')),
      );
    }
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
                                    await app.kickMember(m['user_id'] as String);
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

class ProfileScreen extends StatefulWidget {
  const ProfileScreen({super.key});

  @override
  State<ProfileScreen> createState() => _ProfileScreenState();
}

class _ProfileScreenState extends State<ProfileScreen> {
  List<dynamic> _devices = [];

  @override
  void initState() {
    super.initState();
    _reload();
  }

  Future<void> _reload() async {
    final app = context.read<AppState>();
    if (!app.loggedIn) return;
    try {
      final d = await app.listDevices();
      if (mounted) setState(() => _devices = d);
    } catch (_) {}
  }

  @override
  Widget build(BuildContext context) {
    final app = context.watch<AppState>();
    if (!app.loggedIn) {
      return const Scaffold(
        body: Center(child: Text('请先在「连接」页登录服务器')),
      );
    }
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
            },
          ),
        ],
      ),
    );
  }
}
