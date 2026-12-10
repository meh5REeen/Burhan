import 'dart:convert';
import 'dart:io';

import 'package:burhan/data/api_repository.dart';
import 'package:burhan/models.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

const _analysis = {
  'summary': '1 clauses checked.',
  'missingTitle': 'Blank field: return date of deposit',
  'missingNote': 'This field is left blank in the document.',
  'confidence': 0.91,
  'pageCount': 1,
  'risk': 'high',
  'clauses': [
    {
      'number': '9.2',
      'ref': '9.2',
      'title': 'Security Deposit',
      'summary': 'Forfeit on breach',
      'risk': 'high',
      'original': 'The Employee shall forfeit the security deposit.',
      'page': 2,
      'atStake': 'PKR 255,000',
      'atStakeNote': null,
      'meaning': 'The company can keep only its actual loss.',
      'questions': ['When is the deposit returned?'],
      'source': 'act:S74',
      'sourceVerified': true,
      'urdu': null,
    }
  ],
  'findings': [
    {'title': 'Forfeit', 'detail': 'Limited to loss', 'ref': '9.2', 'risk': 'high', 'missing': false},
    {'title': 'Blank field', 'detail': 'Left blank', 'ref': null, 'risk': 'medium', 'missing': true},
  ],
};

ApiRepository _repo(http.Client client) =>
    ApiRepository(deviceId: 'device-1', baseUrl: 'http://api.test/', client: client);

void main() {
  test('analysis JSON maps to the app models and sends the device id', () async {
    final client = MockClient((req) async {
      expect(req.url.toString(), 'http://api.test/api/v1/documents/doc-1/analysis');
      expect(req.headers['X-Device-Id'], 'device-1');
      return http.Response(jsonEncode(_analysis), 200, headers: {'content-type': 'application/json'});
    });
    final a = await _repo(client).analysis('doc-1');
    expect(a.clauses, hasLength(1));
    final c = a.clauses.single;
    expect(c.ref, '9.2');
    expect(c.risk, Risk.high);
    expect(c.page, 2);
    expect(c.atStake, 'PKR 255,000');
    expect(c.sourceVerified, isTrue);
    expect(a.findings.last.missing, isTrue);
    expect(a.flagged, 2);
    expect(a.confidence, closeTo(0.91, 0.001));
  });

  test('server error detail is shown to the user', () async {
    final client = MockClient((_) async => http.Response(jsonEncode({'detail': 'The document is still being analysed.'}), 409));
    expect(
      () => _repo(client).analysis('doc-1'),
      throwsA(isA<ApiException>().having((e) => e.message, 'message', 'The document is still being analysed.')),
    );
  });

  test('unreachable server gives a readable message', () async {
    final client = MockClient((_) async => throw http.ClientException('connection refused'));
    expect(
      () => _repo(client).documents(),
      throwsA(isA<ApiException>().having((e) => e.message, 'message', contains('Cannot reach the BURHAN server'))),
    );
  });

  test('documents list maps status, risk and kind', () async {
    final client = MockClient((_) async => http.Response(
          jsonEncode([
            {
              'id': 'd1', 'title': 'Offer', 'subtitle': 'Offer · Al-Noor', 'kind': 'employment',
              'date': '2026-12-01T10:00:00Z', 'pages': 4, 'risk': 'medium', 'status': 'ready',
              'stage': 'done', 'progress': 1.0, 'error': null,
            },
            {
              'id': 'd2', 'title': 'NDA', 'subtitle': 'NDA agreement', 'kind': 'nda',
              'date': '2026-12-02T10:00:00Z', 'pages': 1, 'risk': 'none', 'status': 'failed',
              'stage': 'ocr', 'progress': 0.1, 'error': 'ocr: no text',
            },
          ]),
          200,
          // Like the real server: UTF-8 JSON (the subtitle contains '·').
          headers: {'content-type': 'application/json; charset=utf-8'},
        ));
    final docs = await _repo(client).documents();
    expect(docs[0].kind, DocKind.employment);
    expect(docs[0].status, DocStatus.ready);
    expect(docs[0].risk, Risk.medium);
    expect(docs[1].status, DocStatus.failed);
    expect(docs[1].error, 'ocr: no text');
  });

  test('upload sends the pages as multipart, then the analysis is polled to ready', () async {
    final file = File('${Directory.systemTemp.path}/burhan_upload_test.jpg')..writeAsBytesSync([1, 2, 3]);
    var uploadSeen = false;
    final client = MockClient((req) async {
      if (req.method == 'POST' && req.url.path == '/api/v1/documents') {
        uploadSeen = req.body.contains('name="id"') && req.body.contains('name="kind"') && req.body.contains('name="files"');
        return http.Response(jsonEncode({'id': 'd9', 'status': 'queued'}), 202);
      }
      return http.Response(jsonEncode({'id': 'd9', 'status': 'ready', 'risk': 'low', 'progress': 1.0}), 200);
    });
    final doc = LegalDoc(id: 'd9', title: 'T', subtitle: '', kind: DocKind.other, date: DateTime(2026));
    final events = await _repo(client).analyze(doc, files: [ScanPage(path: file.path)]).toList();
    expect(uploadSeen, isTrue);
    expect(events.last.value, 1);
    expect(events.last.risk, Risk.low);
    file.deleteSync();
  });

  test('a failed analysis is reported as failed with the server message', () async {
    final client = MockClient((_) async => http.Response(
          jsonEncode({'id': 'd7', 'status': 'failed', 'progress': 0.1, 'error': 'ocr: no text could be read'}), 200));
    final doc = LegalDoc(id: 'd7', title: 'T', subtitle: '', kind: DocKind.other, date: DateTime(2026));
    final events = await _repo(client).analyze(doc).toList();
    expect(events.single.failed, isTrue);
    expect(events.single.message, 'ocr: no text could be read');
  });
}
