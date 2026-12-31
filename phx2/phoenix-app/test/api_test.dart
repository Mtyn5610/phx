import 'package:flutter_test/flutter_test.dart';
import 'package:phoenix_app/phoenix_api.dart';

void main() {
  test('remote HTTP rejected, no network on unauthenticated API call', () {
    expect(() => PhoenixApi('http://server.example.test'), throwsFormatException);
    final api = PhoenixApi('https://server.example.test');
    expect(() => api.account(), throwsStateError);
  });

  test('login, wallet claim and ciphertext CAS use explicit authenticated calls', () async {
    final calls = <String>[];
    final api = PhoenixApi('https://server.example.test', transport: (method, uri, headers, body) async {
      calls.add('$method ${uri.path}');
      if (uri.path == '/auth/login') {
        expect(headers.containsKey('Authorization'), isFalse);
        return {'access_token': 'synthetic'};
      }
      expect(headers['Authorization'], 'Bearer synthetic');
      if (uri.path == '/payments/claim-message') return {'message': 'sign this'};
      if (uri.path == '/vault/backup') {
        expect(body!['encrypted_blob'], 'encrypted-only');
        expect(body['previous_state_hash'], 'old');
      }
      return {'status': 'ok'};
    });
    await api.authenticate('person@example.test', 'test-only');
    expect(await api.claimMessage('0xsynthetic', 'monthly'), 'sign this');
    await api.upload('encrypted-only', 'digest', 'old');
    expect(calls, ['POST /auth/login','POST /payments/claim-message','PUT /vault/backup']);
  });
}
