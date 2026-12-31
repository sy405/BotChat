import 'dart:typed_data';

import 'package:libsignal/libsignal.dart';

import 'identity.dart';

/// 单聊 E2EE 会话方：身份 + 协议存储 + 加解密。
/// 会话建立流程（Alice 发起）：
///   1. alice.buildSession(bob) 用 bob 的 prekey bundle 建立出站会话
///   2. alice.encrypt(bob, plaintext) -> 密文
///   3. bob.decrypt(alice, ciphertext) -> 明文
class E2eeSession {
  E2eeSession._({
    required this.name,
    required this.registrationId,
    required this.identity,
    required this.address,
    required this.sessionStore,
    required this.identityStore,
    required this.preKeyStore,
    required this.signedPreKeyStore,
    required this.kyberPreKeyStore,
  });

  final String name;
  final int registrationId;
  final E2eeIdentity identity;
  final ProtocolAddress address;
  final InMemorySessionStore sessionStore;
  final InMemoryIdentityKeyStore identityStore;
  final InMemoryPreKeyStore preKeyStore;
  final InMemorySignedPreKeyStore signedPreKeyStore;
  final InMemoryKyberPreKeyStore kyberPreKeyStore;

  static Future<E2eeSession> create(
    String name,
    int deviceId,
    int registrationId,
  ) async {
    await LibSignal.init();
    final identity = await E2eeIdentity.generate();
    final address = ProtocolAddress(name: name, deviceId: deviceId);
    final sessionStore = InMemorySessionStore();
    final identityStore = InMemoryIdentityKeyStore(identity.identityKeyPair, registrationId);
    final preKeyStore = InMemoryPreKeyStore();
    final signedPreKeyStore = InMemorySignedPreKeyStore();
    final kyberPreKeyStore = InMemoryKyberPreKeyStore();
    await preKeyStore.storePreKey(identity.preKey.id(), identity.preKey);
    await signedPreKeyStore.storeSignedPreKey(identity.signedPreKey.id(), identity.signedPreKey);
    await kyberPreKeyStore.storeKyberPreKey(identity.kyberPreKey.id(), identity.kyberPreKey);
    return E2eeSession._(
      name: name,
      registrationId: registrationId,
      identity: identity,
      address: address,
      sessionStore: sessionStore,
      identityStore: identityStore,
      preKeyStore: preKeyStore,
      signedPreKeyStore: signedPreKeyStore,
      kyberPreKeyStore: kyberPreKeyStore,
    );
  }

  /// 供对方建立会话的 prekey bundle。
  PreKeyBundle bundleFor(E2eeSession peer) => PreKeyBundle(
        registrationId: registrationId,
        deviceId: address.deviceId(),
        preKeyId: identity.preKey.id(),
        preKeyPublic: identity.preKey.publicKey(),
        signedPreKeyId: identity.signedPreKey.id(),
        signedPreKeyPublic: identity.signedPreKey.publicKey(),
        signedPreKeySignature: identity.signedPreKey.signature(),
        identityKey: identity.identityKeyPair.publicKey,
        kyberPreKeyId: identity.kyberPreKey.id(),
        kyberPreKeyPublic: identity.kyberPreKey.getPublicKey().serialize(),
        kyberPreKeySignature: identity.kyberPreKey.signature(),
      );

  /// 用对方 bundle 建立出站会话（X3DH/PQXDH）。
  Future<void> buildSession(E2eeSession peer) async {
    final builder = SessionBuilder(
      localAddress: address,
      sessionStore: sessionStore,
      identityKeyStore: identityStore,
    );
    await builder.processPreKeyBundle(peer.address, peer.bundleFor(this));
  }

  SessionCipher _cipher() => SessionCipher(
        localAddress: address,
        sessionStore: sessionStore,
        identityKeyStore: identityStore,
        preKeyStore: preKeyStore,
        signedPreKeyStore: signedPreKeyStore,
        kyberPreKeyStore: kyberPreKeyStore,
      );

  Future<CiphertextMessage> encrypt(E2eeSession peer, List<int> plaintext) =>
      _cipher().encrypt(peer.address, Uint8List.fromList(plaintext));

  Future<List<int>> decrypt(E2eeSession peer, CiphertextMessage ciphertext) async =>
      await _cipher().decrypt(peer.address, ciphertext);
}
