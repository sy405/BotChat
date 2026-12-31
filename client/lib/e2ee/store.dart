import 'dart:convert';

import 'package:shared_preferences/shared_preferences.dart';

import 'identity.dart';

/// E2EE 身份持久化。
/// 原型用 shared_preferences；正式需 flutter_secure_storage（私钥明文存 SP 不安全）。
class E2eeIdentityStore {
  static const _kIdentity = 'botchat.e2ee.identity.v1';

  Future<E2eeIdentity> loadOrGenerate() async {
    final sp = await SharedPreferences.getInstance();
    final raw = sp.getString(_kIdentity);
    if (raw != null && raw.isNotEmpty) {
      return E2eeIdentity.deserialize(base64Decode(raw));
    }
    final id = await E2eeIdentity.generate();
    await sp.setString(_kIdentity, base64Encode(id.serialize()));
    return id;
  }
}
