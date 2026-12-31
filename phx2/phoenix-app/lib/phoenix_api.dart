import 'dart:convert';
import 'dart:io';
import 'dart:typed_data';

typedef ApiTransport = Future<Map<String, dynamic>> Function(
  String method, Uri uri, Map<String, String> headers, Map<String, dynamic>? body);

class ApiException implements Exception {
  final int status;
  const ApiException(this.status);
  @override
  String toString() => 'Phoenix API error ($status)';
}

class PhoenixApi {
  final Uri base;
  final ApiTransport transport;
  String? _token;

  PhoenixApi(String endpoint, {ApiTransport? transport})
      : base = _validateEndpoint(endpoint), transport = transport ?? _http;

  static Uri _validateEndpoint(String endpoint) {
    if (endpoint.trim().contains(RegExp(r'[\s\\\x00-\x1f\x7f\u202a-\u202e\u2066-\u2069]'))) {
      throw const FormatException('Invalid server address');
    }
    final uri = Uri.parse(endpoint.trim());
    if (!uri.hasAuthority || uri.host.isEmpty || uri.userInfo.isNotEmpty ||
        uri.hasQuery || uri.hasFragment) {
      throw const FormatException('Invalid API endpoint');
    }
    final loopback = {'localhost', '127.0.0.1', '::1'}.contains(uri.host);
    if (uri.scheme != 'https' && !(uri.scheme == 'http' && loopback)) {
      throw const FormatException('Remote API requires HTTPS');
    }
    return uri;
  }

  static Future<Map<String, dynamic>> _http(String method, Uri uri,
      Map<String, String> headers, Map<String, dynamic>? body) async {
    final client = HttpClient()..connectionTimeout = const Duration(seconds: 15);
    try {
      final request = await client.openUrl(method, uri).timeout(const Duration(seconds: 15));
      request.followRedirects = false;
      headers.forEach((key, value) => request.headers.set(key, value));
      if (body != null) {
        request.headers.contentType = ContentType.json;
        request.write(jsonEncode(body));
      }
      final response = await request.close().timeout(const Duration(seconds: 15));
      if (response.statusCode < 200 || response.statusCode >= 300) {
        throw ApiException(response.statusCode);
      }
      final bytes = BytesBuilder(copy: false);
      await for (final chunk in response.timeout(const Duration(seconds: 15))) {
        bytes.add(chunk);
        if (bytes.length > 6 * 1024 * 1024) {
          throw const FormatException('Response too large');
        }
      }
      final decoded = jsonDecode(utf8.decode(bytes.takeBytes()));
      if (decoded is! Map<String, dynamic>) throw const FormatException('Invalid API response');
      return decoded;
    } finally {
      client.close(force: true);
    }
  }

  bool get signedIn => _token != null;
  int _generation = 0;
  void signOut() {
    _generation++;
    _token = null;
  }

  Future<void> beginSignup(String email) async {
    signOut();
    final result = await _call('POST', '/auth/signup/start',
        authenticated: false, body: {'email': email}).timeout(const Duration(seconds: 20));
    if (result.length != 1 || result['status'] != 'accepted') {
      throw const FormatException('Unexpected signup response');
    }
  }

  Future<void> finishSignup(String email, String code, String password) async {
    signOut();
    final generation = _generation;
    if (code.length != 43 || !RegExp(r'^[A-Za-z0-9_-]+$').hasMatch(code) ||
        password.runes.length < 8 || password.runes.length > 128) {
      throw const FormatException('Invalid signup fields');
    }
    final result = await _call('POST', '/auth/signup/finish', authenticated: false,
        body: {'email': email, 'code': code, 'password': password}).timeout(const Duration(seconds: 20));
    if (generation != _generation) throw StateError('Cancelled');
    final token = result['access_token'];
    if (result['token_type'] != 'bearer' || token is! String || token.isEmpty ||
        token.length > 4096 || !RegExp(r'^[a-zA-Z0-9._-]+$').hasMatch(token)) {
      throw const FormatException('Invalid signup response');
    }
    _token = token;
  }

  Future<Map<String, dynamic>> _call(String method, String path,
      {Map<String, dynamic>? body, bool authenticated = true}) {
    final headers = <String, String>{'Accept-Language': 'fa', 'Accept': 'application/json'};
    if (authenticated) {
      if (_token == null) throw StateError('Login required');
      headers['Authorization'] = 'Bearer $_token';
    }
    final uri = Uri.parse(base.toString().replaceFirst(RegExp(r'/$'), '') + path);
    return transport(method, uri, headers, body);
  }

  Future<void> authenticate(String email, String password, {bool register = false}) async {
    signOut();
    final result = await _call('POST', register ? '/auth/register' : '/auth/login',
        body: {'email': email, 'password': password}, authenticated: false);
    final token = result['access_token'];
    if (token is! String || token.isEmpty) throw const FormatException('Missing token');
    _token = token;
  }

  Future<Map<String, dynamic>> account() => _call('GET', '/auth/me');
  Future<Map<String, dynamic>> backup() => _call('GET', '/vault/backup');
  Future<Map<String, dynamic>> upload(String encrypted, String digest, String? previous) =>
      _call('PUT', '/vault/backup', body: {
        'encrypted_blob': encrypted, 'state_hash': digest, 'previous_state_hash': previous});
  Future<Map<String, dynamic>> deleteBackup() => _call('DELETE', '/vault/backup');

  Future<String> claimMessage(String txHash, String plan) async {
    final result = await _call('POST','/payments/claim-message',
        body: {'tx_hash': txHash, 'plan_type': plan});
    final message = result['message'];
    if (message is! String || message.isEmpty) throw const FormatException('Invalid claim message');
    return message;
  }

  Future<Map<String, dynamic>> verifyPayment(String txHash, String plan, String signature) =>
      _call('POST','/payments/verify-token',
        body: {'tx_hash': txHash, 'plan_type': plan, 'signature': signature});

  Future<Map<String, dynamic>> authorizeAgent(String prompt) =>
      _call('POST','/agent/ping', body: {'prompt': prompt});
}
