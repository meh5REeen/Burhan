// Renders every screen at the size of a small Android phone (360 x 800 dp, status and navigation bars)
// with text bigger than the app's largest setting. Any overflow (the yellow/black stripe) fails the test.
import 'dart:io';

import 'package:burhan/data/repository.dart';
import 'package:burhan/models.dart';
import 'package:burhan/data/api_repository.dart' show ApiException;
import 'package:burhan/screens/analyzing.dart';
import 'package:burhan/screens/auth.dart';
import 'package:burhan/screens/check_pages.dart';
import 'package:burhan/screens/clause_detail.dart';
import 'package:burhan/screens/doc_actions.dart';
import 'package:burhan/screens/doc_type.dart';
import 'package:burhan/screens/onboarding.dart';
import 'package:burhan/screens/original_viewer.dart';
import 'package:burhan/screens/quiz.dart';
import 'package:burhan/screens/results.dart';
import 'package:burhan/screens/scanner.dart';
import 'package:burhan/screens/shell.dart';
import 'package:burhan/screens/splash.dart';
import 'package:burhan/screens/urdu_clause.dart';
import 'package:burhan/state.dart';
import 'package:burhan/theme.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:provider/provider.dart';
import 'package:shared_preferences/shared_preferences.dart';

const _long = 'Termination of employment without notice or compensation';

final _docs = [
  LegalDoc(id: '1', title: 'Employment letter from Habib Textiles', subtitle: 'EMPLOYMENT LETTER', kind: DocKind.employment, date: DateTime(2026, 12, 7), pages: 12, risk: Risk.high),
  LegalDoc(id: '2', title: 'Shop rental agreement Gulberg', subtitle: 'RENTAL AGREEMENT', kind: DocKind.agreement, date: DateTime(2026, 11, 2), pages: 4, risk: Risk.medium),
  LegalDoc(id: '3', title: 'Non-disclosure agreement', subtitle: 'NDA AGREEMENT', kind: DocKind.nda, date: DateTime(2026, 10, 1), pages: 3, risk: Risk.low),
];

final _clauses = [
  for (var i = 1; i <= 20; i++)
    Clause(
      number: '$i.${i + 10}',
      ref: 'C$i',
      title: i.isEven ? _long : 'Probation',
      summary: 'The employer can end the job at any time during the first six months without giving a reason.',
      risk: Risk.values[i % Risk.values.length],
      original: 'The Employer may terminate this agreement at any time without prior notice and without payment of any compensation whatsoever.',
      page: 1,
      atStake: 'PKR 1,250,000',
      atStakeNote: 'Three months of salary you may not be paid.',
      meaning: 'You could lose your job without warning and without pay for the notice period.',
      questions: const ['Can the notice period be one month for both sides?', 'Is there severance pay?'],
      source: 'Industrial and Commercial Employment (Standing Orders) Ordinance 1968, Order 12',
      sourceVerified: true,
      urdu: 'آجر کسی بھی وقت بغیر اطلاع کے ملازمت ختم کر سکتا ہے۔',
    ),
];

final _analysis = Analysis(
  summary: 'This letter gives the employer wide powers to end your job and keep your deposit. Ask for a fair notice period before you sign.',
  missingTitle: 'No grievance procedure',
  missingNote: 'The letter does not say how to raise a complaint.',
  confidence: 0.86,
  clauses: _clauses,
  findings: [
    for (final c in _clauses.take(8)) Finding(title: c.title, detail: c.summary, ref: c.ref, risk: Risk.high),
    const Finding(title: 'No grievance procedure', detail: 'There is no way to raise a complaint.', missing: true),
  ],
);

class _FakeRepo implements BurhanRepository {
  @override
  Future<List<LegalDoc>> documents() async => _docs;
  @override
  Future<Analysis> analysis(String docId) async => _analysis;
  @override
  Future<List<OriginalPara>> originalPage(String docId, int page) async => [
        for (final c in _clauses.take(6))
          OriginalPara(number: c.number, text: c.original, simple: c.meaning!, heading: c.number.endsWith('1') ? _long : null, risk: c.risk),
      ];
  @override
  Future<int> originalPageCount(String docId) async => 1;
  @override
  String suggestName(DocKind kind) => 'Employment letter';
  @override
  Stream<AnalysisProgress> analyze(LegalDoc doc, {List<ScanPage> files = const []}) => const Stream.empty();
  @override
  Future<void> retry(String docId) async {}
  @override
  Future<AskAnswer> ask(String docId, String question) async => const AskAnswer(
        headline: 'Yes, they can keep the whole deposit',
        body: 'Clause 7 lets the landlord keep the full security deposit if you leave before the end of the term.',
        citations: [Citation('Clause 7.2 Security deposit', verified: true), Citation('Transfer of Property Act 1882, Section 108', verified: true)],
        quoteRef: 'CLAUSE 7.2',
        quote: 'The security deposit shall be forfeited in full.',
        followUps: ['Can I negotiate this?', 'What if the landlord breaks the agreement first?'],
      );
  @override
  Future<List<QuizQuestion>> quiz(String docId) async => const [
        QuizQuestion(
          question: 'How much notice must the employer give before ending your job?',
          options: ['None at all, they can end it any day', 'One month written notice', 'Three months', 'Six months with full pay'],
          correct: 0,
          explanation: 'Clause 4 lets the employer end the job without notice.',
          ref: 'Clause 4.1',
        ),
      ];
  @override
  Future<void> rename(String docId, String title) async {}
  @override
  Future<void> delete(String docId) async {}
  @override
  Future<void> deleteAll() async {}

  @override
  String? token;
  @override
  set onUnauthorized(void Function()? f) {}
  static const _session = AuthSession(token: 'tok', user: UserAccount(id: 'u1', name: 'Abeera Amir', email: 'abeera@example.com'));
  @override
  Future<AuthSession> signUp({required String name, required String email, required String password}) async {
    if (email == 'taken@example.com') throw ApiException('An account with this email already exists. Log in instead.', statusCode: 409);
    return _session;
  }
  @override
  Future<AuthSession> logIn({required String email, required String password}) async {
    if (password != 'right-password') throw ApiException("That email and password don't match. Try again.", statusCode: 401);
    return _session;
  }
  @override
  Future<void> logOut() async {}
}

Future<void> _loadFonts() async {
  final dir = '${Platform.environment['FLUTTER_ROOT']}/bin/cache/artifacts/material_fonts';
  final roboto = FontLoader('Roboto');
  for (final f in ['roboto-regular', 'roboto-medium', 'roboto-bold', 'roboto-black']) {
    final file = File('$dir/$f.ttf');
    if (file.existsSync()) roboto.addFont(Future.value(ByteData.sublistView(file.readAsBytesSync())));
  }
  await roboto.load();
}

late AppState _state;

Future<void> _show(WidgetTester tester, Widget screen, {double textScale = 1.35}) async {
  // Infinix HOT 10S: 720 x 1600 px at 2x, 24 dp status bar, 48 dp navigation bar.
  tester.view.devicePixelRatio = 2;
  tester.view.physicalSize = const Size(720, 1600);
  tester.view.padding = const FakeViewPadding(top: 48, bottom: 96);
  tester.view.viewPadding = const FakeViewPadding(top: 48, bottom: 96);
  addTearDown(tester.view.reset);
  await tester.pumpWidget(ChangeNotifierProvider.value(
    value: _state,
    child: MaterialApp(
      theme: buildTheme(),
      builder: (context, child) => MediaQuery(
        // Inter is a little wider than the Roboto used here, so test above the app's largest size (1.25).
        data: MediaQuery.of(context).copyWith(textScaler: TextScaler.linear(textScale)),
        child: child!,
      ),
      home: screen,
    ),
  ));
  await tester.pump(const Duration(milliseconds: 50));
  await tester.pump(const Duration(milliseconds: 300));
}

void main() {
  setUpAll(() async {
    TestWidgetsFlutterBinding.ensureInitialized();
    T.offlineFonts = true;
    await _loadFonts();
  });

  setUp(() async {
    SharedPreferences.setMockInitialValues({
      'onboarded': true,
      'userName': 'Abeera',
      'authToken': 'tok',
      'userId': 'u1',
      'userEmail': 'abeera@example.com',
    });
    final prefs = await SharedPreferences.getInstance();
    _state = AppState(prefs, _FakeRepo());
    await _state.init();
  });

  for (final scale in [1.0, 1.35]) {
    group('text x$scale', () {
      testWidgets('splash', (t) async {
        await _show(t, const SplashScreen(), textScale: scale);
        await t.pump(const Duration(seconds: 3));
        await t.pump(const Duration(seconds: 1));
      });
      testWidgets('onboarding', (t) => _show(t, const OnboardingScreen(), textScale: scale));
      testWidgets('log in', (t) => _show(t, const LoginScreen(), textScale: scale));
      testWidgets('log in, session ended note', (t) => _show(t, const LoginScreen(notice: 'Your session has ended. Log in again.'), textScale: scale));
      testWidgets('log in, wrong password', (t) async {
        await _show(t, const LoginScreen(), textScale: scale);
        await t.enterText(find.byType(TextField).at(0), 'abeera@example.com');
        await t.enterText(find.byType(TextField).at(1), 'wrong-password');
        await t.tap(find.text('Log in'));
        await t.pump(const Duration(milliseconds: 100));
        expect(find.textContaining("don't match"), findsOneWidget);
      });
      testWidgets('sign up', (t) => _show(t, const SignUpScreen(), textScale: scale));
      testWidgets('sign up, every error showing', (t) async {
        await _show(t, const SignUpScreen(), textScale: scale);
        await t.enterText(find.byType(TextField).at(1), 'not-an-email');
        await t.enterText(find.byType(TextField).at(2), 'short');
        await t.tap(find.text('Create account'));
        await t.pump(const Duration(milliseconds: 100));
        expect(find.text('Enter your name.'), findsOneWidget);
        expect(find.text('Enter a valid email address.'), findsOneWidget);
        expect(find.text('Use at least 8 characters.'), findsOneWidget);
        expect(find.text('Agree to the terms to continue.'), findsOneWidget);
      });
      testWidgets('sign up, strength bar and email taken', (t) async {
        await _show(t, const SignUpScreen(), textScale: scale);
        await t.enterText(find.byType(TextField).at(0), 'Abeera Amir');
        await t.enterText(find.byType(TextField).at(1), 'taken@example.com');
        await t.enterText(find.byType(TextField).at(2), 'longer-pass-123');
        await t.pump();
        expect(find.text('Strong'), findsOneWidget);
        await t.ensureVisible(find.textContaining('I agree'));
        await t.pump();
        await t.tap(find.byType(AnimatedContainer)); // the checkbox; the words hold the terms link
        await t.pump();
        expect(find.byIcon(Icons.check), findsOneWidget);
        await t.ensureVisible(find.text('Create account'));
        await t.pump();
        await t.tap(find.text('Create account'));
        await t.pump(const Duration(milliseconds: 100));
        expect(find.textContaining('already exists'), findsOneWidget);
      });
      testWidgets('terms sheet', (t) async {
        await _show(t, const SignUpScreen(), textScale: scale);
        await t.tap(find.text('Terms and Privacy Policy'));
        await t.pump(const Duration(milliseconds: 500));
        expect(find.text('Terms and privacy'), findsOneWidget);
      });
      for (var tab = 0; tab < 4; tab++) {
        testWidgets('shell tab $tab', (t) async {
          _state.setTab(tab);
          await _show(t, const Shell(), textScale: scale);
        });
      }
      testWidgets('ask with an answer', (t) async {
        _state.askDoc = _docs.first;
        _state.setTab(2);
        await _show(t, const Shell(), textScale: scale);
        await t.tap(find.text('What counts as a breach?'));
        await t.pump(const Duration(milliseconds: 400));
      });
      testWidgets('documents empty', (t) async {
        _state.docs = [];
        _state.setTab(1);
        await _show(t, const Shell(), textScale: scale);
      });
      for (var tab = 0; tab < 3; tab++) {
        testWidgets('results tab $tab', (t) => _show(t, ResultsScreen(doc: _docs.first, initialTab: tab), textScale: scale));
      }
      testWidgets('results clause search with keyboard', (t) async {
        await _show(t, ResultsScreen(doc: _docs.first, initialTab: 1), textScale: scale);
        t.view.viewInsets = const FakeViewPadding(bottom: 600); // keyboard
        await t.pump(const Duration(milliseconds: 300));
      });
      testWidgets('analyzing failed', (t) async {
        final d = _docs.first.copyWith(status: DocStatus.failed, progress: 0.9, error: 'Cannot reach the BURHAN server at http://localhost:8000.');
        _state.docs = [d];
        await _show(t, AnalyzingScreen(doc: d), textScale: scale);
      });
      testWidgets('analyzing, reading page 7 of 12', (t) async {
        final d = _docs.first.copyWith(status: DocStatus.analyzing, progress: 0.2, pages: 12);
        _state.docs = [d];
        await _show(t, AnalyzingScreen(doc: d), textScale: scale);
        expect(find.text('Reading page 7 of 12'), findsOneWidget);
      });
      testWidgets('analyzing 99%', (t) async {
        final d = _docs.first.copyWith(status: DocStatus.analyzing, progress: 0.99);
        _state.docs = [d];
        await _show(t, AnalyzingScreen(doc: d), textScale: scale);
      });
      testWidgets('doc type', (t) => _show(t, DocTypeScreen(pages: [ScanPage()]), textScale: scale));
      testWidgets('clause detail', (t) => _show(t, ClauseDetailScreen(doc: _docs.first, clause: _clauses[1]), textScale: scale));
      testWidgets('urdu clause', (t) => _show(t, UrduClauseScreen(clause: _clauses[1]), textScale: scale));
      testWidgets('english clause', (t) async {
        await _show(t, UrduClauseScreen(clause: _clauses[1]), textScale: scale);
        await t.tap(find.text('English'));
        await t.pump();
      });
      testWidgets('original viewer', (t) => _show(t, OriginalViewerScreen(doc: _docs.first, jumpToRef: 'C2'), textScale: scale));
      testWidgets('quiz', (t) async {
        await _show(t, QuizScreen(doc: _docs.first), textScale: scale);
        await t.tap(find.text('One month written notice'));
        await t.pump();
      });
      testWidgets('check pages', (t) => _show(t, CheckPagesScreen(pages: [ScanPage(), ScanPage(), ScanPage(path: 'C:/x/contract.pdf', isFile: true)]), textScale: scale));
      testWidgets('scanner', (t) => _show(t, const ScannerScreen(), textScale: scale));
      testWidgets('document menu sheet', (t) async {
        await _show(t, Builder(builder: (c) => Scaffold(body: Center(child: TextButton(onPressed: () => showDocActions(c, _docs.first), child: const Text('open'))))), textScale: scale);
        await t.tap(find.text('open'));
        await t.pump(const Duration(milliseconds: 500));
      });
    });
  }

  testWidgets('logging in opens the app and saves the session', (t) async {
    await _state.logOut();
    expect(_state.loggedIn, isFalse);
    await _show(t, const LoginScreen(), textScale: 1.0);
    await t.enterText(find.byType(TextField).at(0), 'abeera@example.com');
    await t.enterText(find.byType(TextField).at(1), 'right-password');
    await t.tap(find.text('Log in'));
    await t.pump(const Duration(milliseconds: 100));
    await t.pump(const Duration(milliseconds: 400));
    expect(_state.loggedIn, isTrue);
    expect(_state.user?.name, 'Abeera Amir');
    expect(_state.prefs.getString('authToken'), 'tok');
    expect(find.byType(Shell), findsOneWidget);
  });

  test('password strength', () {
    expect(PasswordStrength.score('abc'), 1);
    expect(PasswordStrength.score('abcdefgh'), 1);
    expect(PasswordStrength.score('abcdefg1'), 2);
    expect(PasswordStrength.score('abcdefg1!'), 3);
  });
}
