import 'dart:async';
import 'dart:convert';
import 'dart:io' show SocketException;

import 'package:http/http.dart' as http;

import '../clause_format.dart';
import '../models.dart';
import 'repository.dart';

/// Server address. Override at build time, for example:
///   flutter run --dart-define=BURHAN_API_URL=http://192.168.1.20:8000
/// Default: the development laptop's Wi-Fi address (a real phone on the same Wi-Fi).
/// Android emulator: http://10.0.2.2:8000. iOS simulator: http://localhost:8000.
/// If the laptop's IP changes (run `ipconfig`), update it here or pass --dart-define.
const String kApiBaseUrl = String.fromEnvironment('BURHAN_API_URL', defaultValue: 'http://10.202.34.19:8000');

class ApiException implements Exception {
  const ApiException(this.message, {this.transient = false, this.statusCode});
  final String message;

  /// The HTTP status the server answered with, when it answered.
  final int? statusCode;

  /// True when the request never got an answer (connection dropped, timeout), so trying again may work.
  final bool transient;

  @override
  String toString() => message;
}

class ApiRepository implements BurhanRepository {
  ApiRepository({required this.deviceId, String? baseUrl, http.Client? client})
      : _base = (baseUrl ?? kApiBaseUrl).replaceAll(RegExp(r'/+$'), ''),
        _http = client ?? http.Client();

  final String deviceId;
  final String _base;
  final http.Client _http;

  @override
  String? token;

  void Function()? _onUnauthorized;
  @override
  set onUnauthorized(void Function()? f) => _onUnauthorized = f;

  static const _timeout = Duration(seconds: 20);
  static const _uploadTimeout = Duration(minutes: 5);
  static const _askTimeout = Duration(seconds: 90);
  static const _pollInterval = Duration(milliseconds: 1500);

  Map<String, String> get _headers => {
        'X-Device-Id': deviceId,
        'Accept': 'application/json',
        if (token != null) 'Authorization': 'Bearer $token',
      };
  Uri _uri(String path) => Uri.parse('$_base$path');

  Future<dynamic> _send(Future<http.Response> Function() call, {Duration timeout = _timeout, bool authCall = false}) async {
    late http.Response r;
    try {
      r = await call().timeout(timeout);
    } on SocketException {
      throw ApiException('Cannot reach the BURHAN server at $_base. Check that it is running and the address is right.',
          transient: true);
    } on TimeoutException {
      throw const ApiException('The BURHAN server did not answer in time.', transient: true);
    } on http.ClientException {
      throw ApiException('Cannot reach the BURHAN server at $_base.', transient: true);
    }
    if (r.statusCode == 204) return null;
    dynamic body;
    try {
      body = jsonDecode(utf8.decode(r.bodyBytes));
    } catch (_) {
      body = null;
    }
    if (r.statusCode >= 200 && r.statusCode < 300) return body;
    var detail = 'The server returned an error (${r.statusCode}).';
    if (body is Map && body['detail'] is String) detail = body['detail'] as String;
    // A 401 on log-in means a wrong password; anywhere else it means the session is over.
    if (r.statusCode == 401 && !authCall) _onUnauthorized?.call();
    throw ApiException(detail, statusCode: r.statusCode);
  }

  Future<dynamic> _get(String path) => _send(() => _http.get(_uri(path), headers: _headers));

  Future<dynamic> _post(String path, {Map<String, Object?>? json, bool authCall = false, Duration timeout = _timeout}) => _send(
        () => _http.post(
          _uri(path),
          headers: {..._headers, 'Content-Type': 'application/json'},
          body: json == null ? null : jsonEncode(json),
        ),
        authCall: authCall,
        timeout: timeout,
      );

  @override
  Future<AuthSession> signUp({required String name, required String email, required String password}) async {
    final j = await _post('/api/v1/auth/signup', json: {'name': name, 'email': email, 'password': password}, authCall: true);
    return _sessionFromJson(j as Map<String, dynamic>);
  }

  @override
  Future<AuthSession> logIn({required String email, required String password}) async {
    final j = await _post('/api/v1/auth/login', json: {'email': email, 'password': password}, authCall: true);
    return _sessionFromJson(j as Map<String, dynamic>);
  }

  @override
  Future<void> logOut() async {
    if (token == null) return;
    await _post('/api/v1/auth/logout', authCall: true);
  }

  Future<dynamic> _patch(String path, Map<String, Object?> json) => _send(() => _http.patch(
        _uri(path),
        headers: {..._headers, 'Content-Type': 'application/json'},
        body: jsonEncode(json),
      ));

  Future<dynamic> _delete(String path) => _send(() => _http.delete(_uri(path), headers: _headers));

  @override
  Future<List<LegalDoc>> documents() async {
    final list = await _get('/api/v1/documents') as List;
    return [for (final d in list) _docFromJson(d as Map<String, dynamic>)];
  }

  @override
  Future<Analysis> analysis(String docId) async {
    final j = await _get('/api/v1/documents/$docId/analysis') as Map<String, dynamic>;
    return _analysisFromJson(j);
  }

  @override
  Future<List<OriginalPara>> originalPage(String docId, int page) async {
    final list = await _get('/api/v1/documents/$docId/pages/$page') as List;
    return [for (final p in list) _paraFromJson(p as Map<String, dynamic>)];
  }

  @override
  Future<int> originalPageCount(String docId) async {
    final j = await _get('/api/v1/documents/$docId/pages') as Map<String, dynamic>;
    return (j['count'] as num).toInt();
  }

  @override
  String suggestName(DocKind kind) => switch (kind) {
        DocKind.employment => 'Employment letter',
        DocKind.nda => 'NDA agreement',
        DocKind.tenancy => 'Rental agreement',
        DocKind.sale => 'Sale agreement',
        DocKind.service => 'Service agreement',
        DocKind.agreement => 'Agreement',
        DocKind.other => 'Document',
      };

  @override
  Stream<AnalysisProgress> analyze(LegalDoc doc, {List<ScanPage> files = const []}) async* {
    if (files.isNotEmpty) await _upload(doc, files);
    yield* _poll(doc.id);
  }

  Future<void> _upload(LegalDoc doc, List<ScanPage> files) async {
    final req = http.MultipartRequest('POST', _uri('/api/v1/documents'))
      ..headers.addAll(_headers)
      ..fields['id'] = doc.id
      ..fields['title'] = doc.title
      ..fields['kind'] = doc.kind.name;
    for (final f in files) {
      final path = f.path;
      if (path == null) continue;
      req.files.add(await http.MultipartFile.fromPath(
        'files',
        path,
        filename: path.split(RegExp(r'[\\/]')).last,
      ));
    }
    await _send(() async => http.Response.fromStream(await _http.send(req)), timeout: _uploadTimeout);
  }

  /// How many status checks in a row may fail to connect before the app gives up (about 2 minutes).
  static const _maxPollFailures = 20;

  Stream<AnalysisProgress> _poll(String docId) async* {
    var failures = 0;
    while (true) {
      Map<String, dynamic> j;
      try {
        j = await _get('/api/v1/documents/$docId/status') as Map<String, dynamic>;
        failures = 0;
      } on ApiException catch (e) {
        // While the server is busy (slow LLM calls) or the USB tunnel blinks, one status check can drop.
        // The analysis keeps running on the server, so keep checking instead of showing an error.
        if (!e.transient || ++failures >= _maxPollFailures) rethrow;
        await Future<void>.delayed(const Duration(seconds: 3));
        continue;
      }
      final progress = (j['progress'] as num?)?.toDouble() ?? 0;
      final counted = (j['pages'] as num?)?.toInt() ?? 0;
      final pages = counted > 0 ? counted : null;
      switch (j['status']) {
        case 'ready':
          yield AnalysisProgress(1, risk: _risk(j['risk']), pages: pages);
          return;
        case 'failed':
          yield AnalysisProgress(progress, failed: true, message: j['error'] as String? ?? 'The analysis failed.');
          return;
        default:
          yield AnalysisProgress(progress, pages: pages);
      }
      await Future<void>.delayed(_pollInterval);
    }
  }

  @override
  Future<void> retry(String docId) async {
    await _post('/api/v1/documents/$docId/retry');
  }

  @override
  Future<AskAnswer> ask(String docId, String question) async {
    // The answer searches the law and calls the language model, which can take longer than a normal request.
    final j = await _post('/api/v1/documents/$docId/ask', json: {'question': question}, timeout: _askTimeout)
        as Map<String, dynamic>;
    return AskAnswer(
      headline: j['headline'] as String? ?? '',
      body: j['body'] as String? ?? '',
      citations: [
        for (final c in (j['citations'] as List? ?? []))
          Citation((c as Map)['label'] as String, verified: c['verified'] == true),
      ],
      quoteRef: j['quoteRef'] as String?,
      quote: j['quote'] as String?,
      followUps: [for (final f in (j['followUps'] as List? ?? [])) f as String],
    );
  }

  @override
  Future<List<QuizQuestion>> quiz(String docId) async {
    final list = await _get('/api/v1/documents/$docId/quiz') as List;
    return [
      for (final q in list)
        QuizQuestion(
          question: q['question'] as String,
          options: [for (final o in q['options'] as List) o as String],
          correct: (q['correct'] as num).toInt(),
          explanation: q['explanation'] as String? ?? '',
          ref: q['ref'] as String? ?? '',
        ),
    ];
  }

  @override
  Future<void> rename(String docId, String title) async {
    await _patch('/api/v1/documents/$docId', {'title': title});
  }

  @override
  Future<void> delete(String docId) async {
    await _delete('/api/v1/documents/$docId');
  }

  @override
  Future<void> deleteAll() async {
    await _delete('/api/v1/documents');
  }
}

// ---- JSON -> app models. Field names match backend/api/v1/documents.py and backend/services/analysis.py.

Risk _risk(Object? v) => switch (v) {
      'high' => Risk.high,
      'medium' => Risk.medium,
      'low' => Risk.low,
      'safe' => Risk.safe,
      _ => Risk.none,
    };

DocKind _kind(Object? v) => DocKind.values.firstWhere((k) => k.name == v, orElse: () => DocKind.other);

DocStatus _status(Object? v) => switch (v) {
      'ready' => DocStatus.ready,
      'failed' => DocStatus.failed,
      _ => DocStatus.analyzing,
    };

LegalDoc _docFromJson(Map<String, dynamic> j) => LegalDoc(
      id: j['id'] as String,
      title: j['title'] as String,
      subtitle: j['subtitle'] as String? ?? '',
      kind: _kind(j['kind']),
      date: DateTime.tryParse(j['date'] as String? ?? '')?.toLocal() ?? DateTime.now(),
      pages: (j['pages'] as num?)?.toInt() ?? 0,
      risk: _risk(j['risk']),
      status: _status(j['status']),
      progress: (j['progress'] as num?)?.toDouble() ?? 0,
      error: j['error'] as String?,
    );

Clause _clauseFromJson(Map<String, dynamic> j) => Clause(
      number: j['number'] as String,
      ref: j['ref'] as String,
      title: clauseTitle(title: j['title'] as String? ?? '', number: j['number'] as String, original: j['original'] as String? ?? ''),
      summary: j['summary'] as String? ?? '',
      risk: _risk(j['risk']),
      original: j['original'] as String? ?? '',
      page: (j['page'] as num?)?.toInt() ?? 1,
      atStake: j['atStake'] as String?,
      atStakeNote: j['atStakeNote'] as String?,
      meaning: j['meaning'] as String?,
      questions: [for (final q in (j['questions'] as List? ?? [])) q as String],
      source: j['source'] as String?,
      sourceVerified: j['sourceVerified'] == true,
      urdu: j['urdu'] as String?,
    );

Finding _findingFromJson(Map<String, dynamic> j) => Finding(
      title: j['title'] as String,
      detail: j['detail'] as String? ?? '',
      ref: j['ref'] as String?,
      risk: _risk(j['risk']),
      missing: j['missing'] == true,
    );

Analysis _analysisFromJson(Map<String, dynamic> j) => Analysis(
      summary: j['summary'] as String? ?? '',
      missingTitle: j['missingTitle'] as String? ?? '',
      missingNote: j['missingNote'] as String? ?? '',
      confidence: (j['confidence'] as num?)?.toDouble() ?? 0,
      clauses: [for (final c in (j['clauses'] as List? ?? [])) _clauseFromJson(c as Map<String, dynamic>)],
      findings: [for (final f in (j['findings'] as List? ?? [])) _findingFromJson(f as Map<String, dynamic>)],
    );

OriginalPara _paraFromJson(Map<String, dynamic> j) => OriginalPara(
      number: j['number'] as String? ?? '',
      text: j['text'] as String? ?? '',
      simple: j['simple'] as String? ?? '',
      heading: j['heading'] as String?,
      risk: _risk(j['risk']),
    );

AuthSession _sessionFromJson(Map<String, dynamic> j) {
  final u = j['user'] as Map<String, dynamic>;
  return AuthSession(
    token: j['token'] as String,
    user: UserAccount(id: u['id'] as String, name: u['name'] as String, email: u['email'] as String),
  );
}
