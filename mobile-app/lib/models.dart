import 'package:flutter/material.dart';
import 'theme.dart';

enum DocKind { employment, nda, tenancy, sale, service, agreement, other }

/// safe = checked, nothing in it can hurt the signer ("No risk"). none = not checked (too short to judge).
enum Risk { high, medium, low, safe, none }

enum DocStatus { ready, analyzing, failed }

extension DocKindX on DocKind {
  String get tag => switch (this) {
        DocKind.employment => 'EMPLOYMENT',
        DocKind.nda => 'NDA',
        DocKind.tenancy => 'TENANCY',
        DocKind.sale => 'SALE',
        DocKind.service => 'SERVICE',
        DocKind.agreement => 'AGREEMENT',
        DocKind.other => 'OTHER',
      };

  String get fullLabel => switch (this) {
        DocKind.employment => 'EMPLOYMENT LETTER',
        DocKind.nda => 'NDA AGREEMENT',
        DocKind.tenancy => 'RENTAL AGREEMENT',
        DocKind.sale => 'SALE AGREEMENT',
        DocKind.service => 'SERVICE AGREEMENT',
        DocKind.agreement => 'AGREEMENT',
        DocKind.other => 'DOCUMENT',
      };

  Color get tint => switch (this) {
        DocKind.employment => const Color(0xFFF6ECEA),
        DocKind.nda => const Color(0xFFF1F0EB),
        DocKind.tenancy => const Color(0xFFECF0F1),
        DocKind.sale => const Color(0xFFF3EFE6),
        DocKind.service => const Color(0xFFEEEFF3),
        DocKind.agreement => const Color(0xFFF2EEE5),
        DocKind.other => const Color(0xFFEDEEF2),
      };
}

extension RiskX on Risk {
  Color get color => switch (this) {
        Risk.high => C.red,
        Risk.medium => C.amber,
        Risk.low => C.green,
        Risk.safe => C.safe,
        Risk.none => C.line,
      };

  String get label => switch (this) {
        Risk.high => 'High risk',
        Risk.medium => 'Medium risk',
        Risk.low => 'Low risk',
        Risk.safe => 'No risk',
        Risk.none => '',
      };

  /// Soft background for chips and cards in this risk's colour.
  Color get tint => switch (this) {
        Risk.high => C.redTint,
        Risk.medium => C.amberTint,
        Risk.low || Risk.safe => C.greenTint,
        Risk.none => C.surface,
      };
}

const _months = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];

/// A clause reference as people should read it. The server uses an internal id such as
/// "1796668091836_C15" for clauses that have no printed number; show that as "15".
String refLabel(String ref) {
  final m = RegExp(r'^\d+_C(\d+)$').firstMatch(ref.trim());
  return m != null ? m.group(1)! : ref;
}

String fmtDate(DateTime d, {bool year = false}) =>
    '${d.day} ${_months[d.month - 1]}${year ? ' ${d.year}' : ''}';

class ScanPage {
  ScanPage({this.path, this.isFile = false});
  final String? path;
  final bool isFile;
}

class LegalDoc {
  const LegalDoc({
    required this.id,
    required this.title,
    required this.subtitle,
    required this.kind,
    required this.date,
    this.pages = 1,
    this.risk = Risk.none,
    this.status = DocStatus.ready,
    this.progress = 0,
    this.error,
  });

  final String id;
  final String title;
  final String subtitle;
  final DocKind kind;
  final DateTime date;
  final int pages;
  final Risk risk;
  final DocStatus status;
  final double progress;
  final String? error;

  LegalDoc copyWith({
    String? title,
    Risk? risk,
    DocStatus? status,
    double? progress,
    int? pages,
    String? error,
    bool clearError = false,
  }) =>
      LegalDoc(
        id: id,
        title: title ?? this.title,
        subtitle: subtitle,
        kind: kind,
        date: date,
        pages: pages ?? this.pages,
        risk: risk ?? this.risk,
        status: status ?? this.status,
        progress: progress ?? this.progress,
        error: clearError ? null : (error ?? this.error),
      );
}

class Clause {
  const Clause({
    required this.number,
    required this.ref,
    required this.title,
    required this.summary,
    this.risk = Risk.none,
    this.original = '',
    this.page = 1,
    this.atStake,
    this.atStakeNote,
    this.meaning,
    this.questions = const [],
    this.source,
    this.sourceVerified = false,
    this.urdu,
    this.audioSeconds = 42,
  });

  final String number;
  final String ref;
  final String title;
  final String summary;
  final Risk risk;
  final String original;
  final int page;
  final String? atStake;
  final String? atStakeNote;
  final String? meaning;
  final List<String> questions;
  final String? source;
  final bool sourceVerified;
  final String? urdu;
  final int audioSeconds;
}

class Finding {
  const Finding({
    required this.title,
    required this.detail,
    this.ref,
    this.risk = Risk.medium,
    this.missing = false,
  });

  final String title;
  final String detail;
  final String? ref;
  final Risk risk;
  final bool missing;
}

class Analysis {
  const Analysis({
    required this.summary,
    required this.missingTitle,
    required this.missingNote,
    required this.confidence,
    required this.clauses,
    required this.findings,
  });

  final String summary;
  final String missingTitle;
  final String missingNote;
  final double confidence;
  final List<Clause> clauses;
  final List<Finding> findings;

  int get flagged => findings.length;

  int _count(Risk r) => clauses.where((c) => c.risk == r).length;

  /// Clauses a person should look at before signing: high and medium risk.
  int get attention => _count(Risk.high) + _count(Risk.medium);

  /// 0 to 100: how safe the document looks to sign. The server does not send a score, so this is worked out
  /// here from the clause risks: every high-risk clause costs 18 points, medium 7, low 2.
  int get healthScore => (100 - 18 * _count(Risk.high) - 7 * _count(Risk.medium) - 2 * _count(Risk.low)).clamp(0, 100).toInt();

  /// "Good", "Fair" or "Risky", with the colour to draw it in.
  (String, Color) get healthBand {
    final s = healthScore;
    if (s >= 80) return ('Good', C.safe);
    if (s >= 60) return ('Fair', C.amber);
    return ('Risky', C.red);
  }

  List<Risk> get strip {
    final order = [...clauses]..sort((a, b) => a.risk.index.compareTo(b.risk.index));
    return order.map((c) => c.risk).toList();
  }

  /// The number to show for a clause reference ("15", "4.2"), never the internal id.
  String numberOf(String ref) => clauseByRef(ref)?.number ?? refLabel(ref);

  Clause? clauseByRef(String ref) {
    for (final c in clauses) {
      if (c.ref == ref) return c;
    }
    return null;
  }
}

class OriginalPara {
  const OriginalPara({
    required this.number,
    required this.text,
    required this.simple,
    this.heading,
    this.risk = Risk.none,
  });

  final String number;
  final String text;
  final String simple;
  final String? heading;
  final Risk risk;
}

class Citation {
  const Citation(this.label, {this.verified = false});
  final String label;
  final bool verified;
}

class AskAnswer {
  const AskAnswer({
    required this.headline,
    required this.body,
    required this.citations,
    this.quoteRef,
    this.quote,
    this.followUps = const [],
  });

  final String headline;
  final String body;
  final List<Citation> citations;
  final String? quoteRef;
  final String? quote;
  final List<String> followUps;
}

class ChatMsg {
  const ChatMsg.user(this.text)
      : isUser = true,
        answer = null;
  const ChatMsg.bot(this.answer)
      : isUser = false,
        text = '';

  final bool isUser;
  final String text;
  final AskAnswer? answer;
}

class QuizQuestion {
  const QuizQuestion({
    required this.question,
    required this.options,
    required this.correct,
    required this.explanation,
    required this.ref,
  });

  final String question;
  final List<String> options;
  final int correct;
  final String explanation;
  final String ref;
}

class AnalysisProgress {
  const AnalysisProgress(this.value, {this.risk, this.failed = false, this.message, this.pages});
  final double value;

  /// Pages in the document, once the server knows (it counts them while reading).
  final int? pages;
  final Risk? risk;
  final bool failed;
  final String? message;
}

/// The logged-in person.
class UserAccount {
  const UserAccount({required this.id, required this.name, required this.email});
  final String id;
  final String name;
  final String email;
}

/// What sign-up and log-in return: the account and the token the app sends with every request.
class AuthSession {
  const AuthSession({required this.token, required this.user});
  final String token;
  final UserAccount user;
}
