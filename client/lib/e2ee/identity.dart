import 'package:libsignal/libsignal.dart';

/// 单聊 E2EE 身份：设备身份密钥对 + 一次性预密钥。
///
/// 原型阶段：密钥对在内存中生成，公钥可导出（后续上传服务器做 prekey bundle）。
/// 私钥持久化需接入平台安全存储（flutter_secure_storage / Keystore / DPAPI）。
class E2eeIdentity {
  E2eeIdentity._(this.identityKeyPair, this.preKey, this.signedPreKey, this.kyberPreKey);

  final IdentityKeyPair identityKeyPair;
  final PreKeyRecord preKey;
  final SignedPreKeyRecord signedPreKey;
  final KyberPreKeyRecord kyberPreKey;

  /// 生成全新身份（含身份密钥、一次性预密钥、签名预密钥、后量子 Kyber 预密钥）。
  static Future<E2eeIdentity> generate() async {
    await LibSignal.init();
    final identity = IdentityKeyPair.generate();
    final preKeyPriv = PrivateKey.generate();
    final preKey = PreKeyRecord(
      id: 1,
      publicKey: preKeyPriv.getPublicKey(),
      privateKey: preKeyPriv,
    );
    final signedPreKeyPriv = PrivateKey.generate();
    final signedPreKey = SignedPreKeyRecord(
      id: 1,
      timestamp: BigInt.from(DateTime.now().millisecondsSinceEpoch),
      publicKey: signedPreKeyPriv.getPublicKey(),
      privateKey: signedPreKeyPriv,
      signature: identity.sign(message: signedPreKeyPriv.getPublicKey().serialize().toList()),
    );
    final kyber = KyberKeyPair.generate();
    final kyberPreKey = KyberPreKeyRecord.create(
      id: 1,
      timestamp: BigInt.from(DateTime.now().millisecondsSinceEpoch),
      keyPair: kyber,
      signature: identity.sign(message: kyber.getPublicKey().serialize().toList()),
    );
    return E2eeIdentity._(identity, preKey, signedPreKey, kyberPreKey);
  }

  List<int> get identityPublicKey => identityKeyPair.publicKey;
  List<int> get preKeyPublic => preKey.publicKey();
  List<int> get signedPreKeyPublic => signedPreKey.publicKey();
  List<int> get kyberPreKeyPublic => kyberPreKey.getPublicKey().serialize().toList();
}
