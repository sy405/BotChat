import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../core/api_client.dart';
import '../core/storage.dart';
import '../services/app_state.dart';
import 'home_screen.dart';

/// 登录 / 注册。已登录则直接跳聊天主界面。
class LoginScreen extends StatefulWidget {
  const LoginScreen({super.key, required this.server});
  final SavedServer server;

  @override
  State<LoginScreen> createState() => _LoginScreenState();
}

class _LoginScreenState extends State<LoginScreen> {
  final _userCtrl = TextEditingController();
  final _passCtrl = TextEditingController();
  final _emailCtrl = TextEditingController();
  final _nickCtrl = TextEditingController();
  final _inviteCtrl = TextEditingController();
  final _setupTokenCtrl = TextEditingController();
  final _serverNameCtrl = TextEditingController();
  bool _registerMode = false;
  bool _setupMode = false;
  bool _checking = true;
  bool _obscure = true;
  bool _loading = false;
  String? _err;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addPostFrameCallback((_) => _maybeGoHome());
    _checkSetup();
  }

  /// 探测服务器是否已完成初始化；未初始化则进入「初始化」模式。
  Future<void> _checkSetup() async {
    try {
      final probe = ApiClient(widget.server.baseUrl);
      final status = await probe.setupStatus();
      if (!mounted) return;
      setState(() => _setupMode = status['initialized'] == false);
    } catch (_) {
      // 探测失败（旧服务端无该接口）则保持登录/注册模式
      if (mounted) setState(() => _setupMode = false);
    } finally {
      if (mounted) setState(() => _checking = false);
    }
  }

  Future<void> _maybeGoHome() async {
    final app = context.read<AppState>();
    if (app.loggedIn && app.current?.baseUrl == widget.server.baseUrl) {
      await _goHome();
    }
  }

  Future<void> _goHome() async {
    if (!mounted) return;
    await Navigator.pushReplacement(
      context,
      MaterialPageRoute(builder: (_) => const HomeScreen()),
    );
  }

  Future<void> _submitSetup() async {
    final app = context.read<AppState>();
    final token = _setupTokenCtrl.text.trim();
    final username = _userCtrl.text.trim();
    final password = _passCtrl.text;
    if (token.length < 8) {
      setState(() => _err = '请粘贴服务器初始化令牌');
      return;
    }
    if (username.length < 2) {
      setState(() => _err = '用户名至少 2 个字符');
      return;
    }
    if (password.length < 8) {
      setState(() => _err = '密码至少 8 个字符');
      return;
    }
    setState(() {
      _loading = true;
      _err = null;
    });
    try {
      await app.setupOwner(
        setupToken: token,
        username: username,
        password: password,
        displayName:
            _nickCtrl.text.trim().isEmpty ? null : _nickCtrl.text.trim(),
        serverName: _serverNameCtrl.text.trim().isEmpty
            ? null
            : _serverNameCtrl.text.trim(),
      );
      if (!mounted) return;
      if (app.loggedIn) {
        await _goHome();
      } else {
        setState(() => _err = app.error ?? '初始化失败');
      }
    } on ApiException catch (e) {
      setState(() => _err = e.message);
    } catch (e) {
      setState(() => _err = '$e');
    } finally {
      if (mounted) setState(() => _loading = false);
    }
  }

  Future<void> _submit() async {
    if (_setupMode) return _submitSetup();
    final app = context.read<AppState>();
    final username = _userCtrl.text.trim();
    final password = _passCtrl.text;
    if (username.length < 2) {
      setState(() => _err = '用户名至少 2 个字符');
      return;
    }
    if (password.length < 8) {
      setState(() => _err = '密码至少 8 个字符');
      return;
    }
    setState(() {
      _loading = true;
      _err = null;
    });
    try {
      if (_registerMode) {
        await app.register(username, password,
            email: _emailCtrl.text.trim().isEmpty ? null : _emailCtrl.text.trim(),
            displayName: _nickCtrl.text.trim().isEmpty ? null : _nickCtrl.text.trim(),
            inviteCode:
                _inviteCtrl.text.trim().isEmpty ? null : _inviteCtrl.text.trim());
      } else {
        await app.login(username, password);
      }
      if (!mounted) return;
      if (app.loggedIn) {
        await _goHome();
      } else {
        setState(() => _err = app.error ?? '登录失败');
      }
    } on ApiException catch (e) {
      setState(() => _err = e.message);
    } catch (e) {
      setState(() => _err = '$e');
    } finally {
      if (mounted) setState(() => _loading = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final app = context.watch<AppState>();

    return Scaffold(
      appBar: AppBar(
        title: Text(
            _setupMode ? '初始化服务器' : (_registerMode ? '注册账号' : '登录')),
        actions: [
          if (!_setupMode)
            IconButton(
              tooltip: '切换登录/注册',
              onPressed: () => setState(() => _registerMode = !_registerMode),
              icon: Icon(_registerMode ? Icons.login : Icons.person_add_alt),
            ),
        ],
      ),
      body: Center(
        child: SingleChildScrollView(
          padding: const EdgeInsets.all(24),
          child: ConstrainedBox(
            constraints: const BoxConstraints(maxWidth: 420),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                Row(
                  children: [
                    Icon(Icons.dns_rounded, color: theme.colorScheme.primary),
                    const SizedBox(width: 8),
                    Expanded(
                      child: Text(
                        widget.server.baseUrl,
                        style: theme.textTheme.bodyMedium
                            ?.copyWith(color: theme.colorScheme.onSurfaceVariant),
                      ),
                    ),
                  ],
                ),
                const SizedBox(height: 20),
                if (_checking)
                  const Padding(
                    padding: EdgeInsets.symmetric(vertical: 24),
                    child: Center(child: CircularProgressIndicator()),
                  ),
                if (!_checking && _setupMode) ...[
                  TextField(
                    controller: _setupTokenCtrl,
                    autocorrect: false,
                    decoration: const InputDecoration(
                      labelText: '初始化令牌（服务器 .setup-token 文件内容）',
                      prefixIcon: Icon(Icons.key_outlined),
                    ),
                  ),
                  const SizedBox(height: 14),
                  TextField(
                    controller: _serverNameCtrl,
                    decoration: const InputDecoration(
                      labelText: '服务器名称（可选）',
                      prefixIcon: Icon(Icons.dns_outlined),
                    ),
                  ),
                ],
                TextField(
                  controller: _userCtrl,
                  textInputAction: TextInputAction.next,
                  decoration: const InputDecoration(
                      labelText: '用户名', prefixIcon: Icon(Icons.person_outline)),
                ),
                const SizedBox(height: 14),
                TextField(
                  controller: _passCtrl,
                  obscureText: _obscure,
                  onSubmitted: (_) => _loading ? null : _submit(),
                  decoration: InputDecoration(
                    labelText: '密码',
                    prefixIcon: const Icon(Icons.lock_outline),
                    suffixIcon: IconButton(
                      onPressed: () => setState(() => _obscure = !_obscure),
                      icon: Icon(
                          _obscure ? Icons.visibility_off : Icons.visibility),
                    ),
                  ),
                ),
                if (_registerMode) ...[
                  const SizedBox(height: 14),
                  TextField(
                    controller: _inviteCtrl,
                    autocorrect: false,
                    decoration: const InputDecoration(
                        labelText: '邀请码（服务器默认邀请制，必填）',
                        prefixIcon: Icon(Icons.key_outlined)),
                  ),
                  const SizedBox(height: 14),
                  TextField(
                    controller: _nickCtrl,
                    decoration: const InputDecoration(
                        labelText: '昵称（可选）',
                        prefixIcon: Icon(Icons.badge_outlined)),
                  ),
                  const SizedBox(height: 14),
                  TextField(
                    controller: _emailCtrl,
                    keyboardType: TextInputType.emailAddress,
                    decoration: const InputDecoration(
                        labelText: '邮箱（可选）',
                        prefixIcon: Icon(Icons.mail_outline)),
                  ),
                ],
                if (_err != null) ...[
                  const SizedBox(height: 14),
                  Container(
                    padding: const EdgeInsets.all(12),
                    decoration: BoxDecoration(
                      color: theme.colorScheme.errorContainer.withValues(alpha: 0.6),
                      borderRadius: BorderRadius.circular(10),
                    ),
                    child: Text(_err!,
                        style: TextStyle(color: theme.colorScheme.onErrorContainer)),
                  ),
                ],
                if (app.error != null) ...[
                  const SizedBox(height: 10),
                  Text(app.error!,
                      style: TextStyle(color: theme.colorScheme.error)),
                ],
                const SizedBox(height: 20),
                FilledButton(
                  onPressed: _loading ? null : _submit,
                  child: _loading
                      ? const SizedBox(
                          width: 20,
                          height: 20,
                          child: CircularProgressIndicator(strokeWidth: 2))
                      : Text(_setupMode
                          ? '初始化并进入'
                          : (_registerMode ? '注册并进入' : '登录')),
                ),
                const SizedBox(height: 12),
                if (!_setupMode)
                  TextButton(
                    onPressed: () => setState(() => _registerMode = !_registerMode),
                    child: Text(_registerMode ? '已有账号？去登录' : '没有账号？注册一个'),
                  ),
                const SizedBox(height: 4),
                Text(
                  _setupMode
                      ? '该服务器尚未初始化。请使用管理员提供的初始化令牌创建第一个账号（Owner）。'
                      : '这是该服务器上的独立账号。换服务器需要重新注册。',
                  textAlign: TextAlign.center,
                  style: theme.textTheme.bodySmall
                      ?.copyWith(color: theme.colorScheme.onSurfaceVariant),
                ),
              ],
            ),
          ),
        ),
      ),
    );
  }
}
