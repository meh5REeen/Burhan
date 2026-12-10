// Groups a document's clauses the way the contract itself is organised, for the clause list:
// the opening (parties, recitals), each numbered section under its title, then the signatures and closing.
import 'clause_format.dart';
import 'models.dart';

class ClauseGroup {
  ClauseGroup(this.label, this.clauses);
  final String? label; // "OPENING", "5 · Confidentiality, Conflict of Interest & Covenants", ...
  final List<Clause> clauses;
}

/// True when the clause has a real number in the document; the server numbers the others by position only.
bool hasOwnNumber(Clause c) => c.ref == c.number;

/// What goes in the clause's number badge: its number, or the letter of a recital ("A"), or nothing.
String badgeOf(Clause c) {
  if (hasOwnNumber(c)) return cleanNumber(c.number);
  final first = clauseBlocks(c.original).firstOrNull;
  return first?.marker ?? '';
}

String _top(Clause c) => cleanNumber(c.number).split('.').first;

/// The title of numbered section [top], taken from the clause text that starts it ("5. Confidentiality ...").
String? _sectionTitle(String top, List<Clause> clauses) {
  for (final c in clauses) {
    for (final b in clauseBlocks(c.original)) {
      if (b.heading && b.marker == top) return b.text;
    }
  }
  return null;
}

List<ClauseGroup> groupClauses(List<Clause> all) {
  final first = all.indexWhere(hasOwnNumber);
  if (first < 0) return [ClauseGroup(null, all)];
  final last = all.lastIndexWhere(hasOwnNumber);
  final groups = <ClauseGroup>[];
  if (first > 0) groups.add(ClauseGroup('OPENING', all.sublist(0, first)));
  final body = all.sublist(first, last + 1);
  final nested = body.any((c) => hasOwnNumber(c) && cleanNumber(c.number).contains('.'));
  if (!nested) {
    groups.add(ClauseGroup(first > 0 || last < all.length - 1 ? 'CLAUSES' : null, body));
  } else {
    // Consecutive clauses under the same top-level number form a section; unnumbered ones stay with the section above.
    String? top;
    var current = <Clause>[];
    void flush() {
      if (current.isEmpty) return;
      final title = top == null ? null : _sectionTitle(top, current);
      groups.add(ClauseGroup(top == null ? null : (title == null ? 'SECTION $top' : '$top · $title'), current));
      current = <Clause>[];
    }

    for (final c in body) {
      if (hasOwnNumber(c) && _top(c) != top) {
        flush();
        top = _top(c);
      }
      current.add(c);
    }
    flush();
  }
  if (last < all.length - 1) groups.add(ClauseGroup('SIGNATURES & CLOSING', all.sublist(last + 1)));
  return groups;
}

/// The title to show in a list row. A section's first clause carries the section title, which the list already
/// shows above it, so the row uses the clause's own opening words instead.
String rowTitle(Clause c, String? groupLabel) {
  if (groupLabel == null || !groupLabel.endsWith(' · ${c.title}')) return c.title;
  final own = clauseBlocks(c.original).where((b) => !b.heading).firstOrNull;
  return own == null ? c.title : openingWords(own.text, max: 70);
}
