import 'dart:async';
import 'dart:math';

import 'package:flutter/material.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'data/repository.dart';
import 'models.dart';

/// Anonymous installation id, created once. The server scopes documents to it (X-Device-Id).
String ensureDeviceId(SharedPreferences prefs) {
  final existing = prefs.getString('deviceId');
  if (existing != null && existing.isNotEmpty) return existing;
  final rnd = Random.secure();
  final id = List.generate(16, (_) => rnd.nextInt(256).toRadixString(16).padLeft(2, '0')).join();
  prefs.setString('deviceId', id);
  return id;
}

class AppState extends ChangeNotifier {
  AppState(this.prefs, this.repo);

  final SharedPreferences prefs;
  final BurhanRepository repo;

  String userName = '';
  UserAccount? user;
  bool get loggedIn => repo.token != null;

  /// Called after the user logs out, or when the server ends the session; the app shows the log-in screen.
  /// Called when the account signs out, by choice or because the server ended the session (then with a note to show).
  void Function(String? notice)? onSessionEnded;

  List<LegalDoc> docs = [];
  String? loadError;
  final Map<String, AnalysisProgress> _progress = {};
  final Map<String, StreamSubscription<AnalysisProgress>> _subs = {};

  int tab = 0;
  LegalDoc? askDoc;
  String? _pendingQuestion;

  bool onboarded = false;
  bool urdu = false;
  int textSize = 1;
  bool readAloud = true;
  bool highContrast = false;
  bool offlineLaw = true;
  int autoDeleteMonths = 12;

  static const _scales = [0.9, 1.0, 1.12, 1.25];
  double get textScale => _scales[textSize];

  Future<void> init() async {
    onboarded = prefs.getBool('onboarded') ?? false;
    urdu = prefs.getBool('urdu') ?? false;
    textSize = prefs.getInt('textSize') ?? 1;
    readAloud = prefs.getBool('readAloud') ?? true;
    highContrast = prefs.getBool('highContrast') ?? false;
    offlineLaw = prefs.getBool('offlineLaw') ?? true;
    autoDeleteMonths = prefs.getInt('autoDelete') ?? 12;
    userName = prefs.getString('userName') ?? '';
    final token = prefs.getString('authToken');
    final id = prefs.getString('userId');
    if (token != null && id != null) {
      repo.token = token;
      user = UserAccount(id: id, name: userName, email: prefs.getString('userEmail') ?? '');
    }
    repo.onUnauthorized = () => _endSession(notice: 'Your session has ended. Log in again.');
    notifyListeners();
    if (loggedIn) await loadDocuments();
  }

  // --- account -------------------------------------------------------------------------------------------------

  Future<void> signUp({required String name, required String email, required String password}) async =>
      _startSession(await repo.signUp(name: name.trim(), email: email.trim(), password: password));

  Future<void> logIn({required String email, required String password}) async =>
      _startSession(await repo.logIn(email: email.trim(), password: password));

  Future<void> _startSession(AuthSession session) async {
    repo.token = session.token;
    user = session.user;
    userName = session.user.name;
    await prefs.setString('authToken', session.token);
    await prefs.setString('userId', session.user.id);
    await prefs.setString('userEmail', session.user.email);
    await prefs.setString('userName', session.user.name);
    tab = 0;
    notifyListeners();
    await loadDocuments();
  }

  /// Ends the session on the server (if it can be reached) and on this phone.
  Future<void> logOut() async {
    try {
      await repo.logOut();
    } catch (_) {
      // Offline: the phone forgets the token anyway; the server session expires unused.
    }
    await _endSession();
  }

  Future<void> _endSession({String? notice}) async {
    if (!loggedIn && user == null) return;
    repo.token = null;
    user = null;
    for (final s in _subs.values) {
      s.cancel();
    }
    _subs.clear();
    _progress.clear();
    docs = [];
    askDoc = null;
    tab = 0;
    for (final k in ['authToken', 'userId', 'userEmail']) {
      await prefs.remove(k);
    }
    notifyListeners();
    onSessionEnded?.call(notice);
  }

  Future<void> loadDocuments() async {
    try {
      docs = await repo.documents();
      loadError = null;
    } catch (e) {
      loadError = '$e';
    }
    for (final d in docs) {
      if (d.status == DocStatus.analyzing) _run(d);
    }
    notifyListeners();
  }

  List<LegalDoc> get readyDocs => docs.where((d) => d.status == DocStatus.ready).toList();

  int get attentionClauses => docs
      .where((d) => d.status == DocStatus.ready && (d.risk == Risk.high || d.risk == Risk.medium))
      .length;

  AnalysisProgress progressOf(LegalDoc d) => _progress[d.id] ?? AnalysisProgress(d.progress);

  LegalDoc? byId(String id) {
    for (final d in docs) {
      if (d.id == id) return d;
    }
    return null;
  }

  void setTab(int i) {
    tab = i;
    notifyListeners();
  }

  void openAsk(BuildContext context, LegalDoc doc, {String? question}) {
    askDoc = doc;
    _pendingQuestion = question;
    tab = 2;
    notifyListeners();
    Navigator.of(context).popUntil((r) => r.isFirst);
  }

  String? takePending() {
    final q = _pendingQuestion;
    _pendingQuestion = null;
    return q;
  }

  void setAskDoc(LegalDoc d) {
    askDoc = d;
    notifyListeners();
  }

  Future<void> finishOnboarding() async {
    onboarded = true;
    await prefs.setBool('onboarded', true);
    notifyListeners();
  }

  Future<void> setUrdu(bool v) async {
    urdu = v;
    await prefs.setBool('urdu', v);
    notifyListeners();
  }

  Future<void> setTextSize(int v) async {
    textSize = v;
    await prefs.setInt('textSize', v);
    notifyListeners();
  }

  Future<void> setReadAloud(bool v) async {
    readAloud = v;
    await prefs.setBool('readAloud', v);
    notifyListeners();
  }

  Future<void> setHighContrast(bool v) async {
    highContrast = v;
    await prefs.setBool('highContrast', v);
    notifyListeners();
  }

  Future<void> setOfflineLaw(bool v) async {
    offlineLaw = v;
    await prefs.setBool('offlineLaw', v);
    notifyListeners();
  }

  Future<void> setAutoDelete(int months) async {
    autoDeleteMonths = months;
    await prefs.setInt('autoDelete', months);
    notifyListeners();
  }

  /// Creates the document on the server (uploading [files] in order) and follows its analysis.
  LegalDoc createDoc({
    required DocKind kind,
    required String name,
    required List<ScanPage> files,
  }) {
    final doc = LegalDoc(
      id: DateTime.now().millisecondsSinceEpoch.toString(),
      title: name,
      subtitle: kind.fullLabel,
      kind: kind,
      date: DateTime.now(),
      pages: files.length,
      status: DocStatus.analyzing,
    );
    docs = [doc, ...docs];
    notifyListeners();
    _run(doc, files: files);
    return doc;
  }

  Future<void> retry(LegalDoc doc) async {
    _progress.remove(doc.id);
    _replace(doc.id, (d) => d.copyWith(status: DocStatus.analyzing, progress: 0, clearError: true));
    try {
      await repo.retry(doc.id);
    } catch (e) {
      _replace(doc.id, (d) => d.copyWith(status: DocStatus.failed, error: '$e'));
      return;
    }
    _run(byId(doc.id) ?? doc);
  }

  void _run(LegalDoc doc, {List<ScanPage> files = const []}) {
    _subs[doc.id]?.cancel();
    _subs[doc.id] = repo.analyze(doc, files: files).listen(
      (p) {
        _progress[doc.id] = p;
        if (p.failed) {
          _replace(doc.id, (d) => d.copyWith(status: DocStatus.failed, progress: p.value, error: p.message));
        } else if (p.value >= 1) {
          _replace(doc.id, (d) => d.copyWith(status: DocStatus.ready, risk: p.risk ?? Risk.medium, progress: 1, pages: p.pages, clearError: true));
        } else {
          _replace(doc.id, (d) => d.copyWith(progress: p.value, pages: p.pages));
        }
      },
      onError: (Object e) => _replace(doc.id, (d) => d.copyWith(status: DocStatus.failed, error: '$e')),
    );
  }

  void _replace(String id, LegalDoc Function(LegalDoc) f) {
    docs = [for (final d in docs) d.id == id ? f(d) : d];
    notifyListeners();
  }

  Future<void> rename(LegalDoc doc, String title) async {
    await repo.rename(doc.id, title);
    _replace(doc.id, (d) => d.copyWith(title: title));
  }

  Future<void> remove(LegalDoc doc) async {
    await repo.delete(doc.id);
    _subs.remove(doc.id)?.cancel();
    docs = docs.where((d) => d.id != doc.id).toList();
    if (askDoc?.id == doc.id) askDoc = null;
    notifyListeners();
  }

  Future<void> removeAll() async {
    await repo.deleteAll();
    for (final s in _subs.values) {
      s.cancel();
    }
    _subs.clear();
    docs = [];
    askDoc = null;
    notifyListeners();
  }

  @override
  void dispose() {
    for (final s in _subs.values) {
      s.cancel();
    }
    super.dispose();
  }
}
