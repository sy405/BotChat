import 'dart:convert';

import 'package:libsignal/libsignal.dart';

/// 单聊 E2EE 身份：设备身份密钥对 + 一次性预密钥。
///
/// identity 为长期密钥，必须持久化；prekey/signedPrekey/kyber 可重生成。
class E2eeIdentity {
  E2eeIdentity._(this.identityKeyPair, this.preKey, this.signedPreKey, this.kyberPreKey);

  final IdentityKeyPair identityKeyPair;
  final PreKeyRecord preKey;
  final SignedPreKeyRecord signedPreKey;
  final KyberPreKeyRecord kyberPreKey;

  static Future<E2eeIdentity> generate() async {
    await LibSignal.init();
    return _withIdentity(IdentityKeyPair.generate());
  }

  static Future<E2eeIdentity> deserialize(List<int> bytes) async {
    await LibSignal.init();
    return _withIdentity(IdentityKeyPair.deserialize(bytes: bytes));
  }

  static E2eeIdentity _withIdentity(IdentityKeyPair identity) {
    final preKeyPriv = PrivateKey.generate();
    final preKey = PreKeyRecord(
      id: 1,
      publicKey: preKeyPriv.getPublicKey(),
      privateKey: preKeyPriv,
    );
    final signedPriv = PrivateKey.generate();
    final ts = BigInt.from(DateTime.now().millisecondsSinceEpoch);
    final signedPreKey = SignedPreKeyRecord(
      id: 1,
      timestamp: ts,
      publicKey: signedPriv.getPublicKey(),
      privateKey: signedPriv,
      signature: identity.sign(message: signedPriv.getPublicKey().serialize().toList()),
    );
    final kyber = KyberKeyPair.generate();
    final kyberPreKey = KyberPreKeyRecord.create(
      id: 1,
      timestamp: ts,
      keyPair: kyber,
      signature: identity.sign(message: kyber.getPublicKey().serialize().toList()),
    );
    return E2eeIdentity._(identity, preKey, signedPreKey, kyberPreKey);
  }

  /// 序列化（含私钥，需安全存储）。
  List<int> serialize() => identityKeyPair.serialize();

  List<int> get identityPublicKey => identityKeyPair.publicKey;
  List<int> get preKeyPublic => preKey.publicKey();
  List<int> get signedPreKeyPublic => signedPreKey.publicKey();
  List<int> get kyberPreKeyPublic => kyberPreKey.getPublicKey().serialize().toList();

  /// 序列化为上传服务端的 prekey bundle JSON（公钥，不含私钥）。
  String bundleJson() => jsonEncode({
        'identity_key': base64Encode(identityPublicKey),
        'pre_key_id': preKey.id(),
        'pre_key_public': base64Encode(preKeyPublic),
        'signed_pre_key_id': signedPreKey.id(),
        'signed_pre_key_public': base64Encode(signedPreKeyPublic),
        'signed_pre_key_signature': base64Encode(signedPreKey.signature()),
        'kyber_pre_key_id': kyberPreKey.id(),
        'kyber_pre_key_public': base64Encode(kyberPreKeyPublic),
        'kyber_pre_key_signature': base64Encode(kyberPreKey.signature()),
      });
}
