import '../models.dart';

/// Everything the app needs from the server. ApiRepository is the only implementation.
abstract class BurhanRepository {
  /// The session token sent with every request; null when logged out.
  String? get token;
  set token(String? value);

  /// Called when the server says the session is no longer valid (logged out elsewhere, or expired).
  set onUnauthorized(void Function()? f);

  Future<AuthSession> signUp({required String name, required String email, required String password});
  Future<AuthSession> logIn({required String email, required String password});
  Future<void> logOut();

  Future<List<LegalDoc>> documents();
  Future<Analysis> analysis(String docId);
  Future<List<OriginalPara>> originalPage(String docId, int page);
  Future<int> originalPageCount(String docId);
  String suggestName(DocKind kind);

  /// Uploads [files] (pages in order) when given, then reports progress until the analysis is ready or failed.
  /// With no files it only follows an analysis that is already running (used when the app restarts).
  Stream<AnalysisProgress> analyze(LegalDoc doc, {List<ScanPage> files = const []});
  Future<void> retry(String docId);
  Future<AskAnswer> ask(String docId, String question);
  Future<List<QuizQuestion>> quiz(String docId);
  Future<void> rename(String docId, String title);
  Future<void> delete(String docId);
  Future<void> deleteAll();
}
