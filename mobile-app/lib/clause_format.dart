// Turns clause text read from a scanned page into tidy blocks for display.
//
// OCR keeps the page's line breaks ("disclose or use for unauthorized purposes\nany confidential ..."), so text shown
// as-is looks ragged. Here lines are joined back into paragraphs, and a new block starts only at a clause marker
// ("4.2.", "5.", "(a)", "A.", "۱۔") or a blank line. A short numbered line followed by more text ("5. Confidentiality,
// Conflict of Interest & Covenants") is a section title.

final _urduScript = RegExp(r'[؀-ۿ]');
// "4.2." / "4.2" / "5." / "5)" (a bare "2017 of ..." is a wrapped line, not a marker), "(a)" / "a)" / "(iv)", "A."
final _enMarker = RegExp(r'^\s*(\d{1,3}(?:\.\d{1,3})+\.?|\d{1,3}[.)]|\(?[a-z]\)|\(?[ivxlc]{1,5}\)|[A-Z]\.)\s+(\S.*)$');
final _urMarker = RegExp(r'^\s*([\d۰-۹]{1,3}(?:\.[\d۰-۹]{1,3})*)\s*[۔.)\-]\s*(\S.*)$');
final _sentenceEnd = RegExp(r'[.;:,،۔]$');

class ClauseBlock {
  const ClauseBlock(this.text, {this.marker, this.heading = false});
  final String? marker; // shown in the number column, e.g. "4.2", "(a)"
  final String text;
  final bool heading; // a section title such as "Confidentiality, Conflict of Interest & Covenants"

  @override
  String toString() => '${heading ? '#' : ''}${marker ?? '-'}|$text';
}

bool isUrdu(String text) => _urduScript.hasMatch(text);

String _cleanMarker(String m) {
  m = m.trim();
  if (m.startsWith('(')) return m; // "(a)" keeps its brackets
  return m.replaceFirst(RegExp(r'[.)]$'), '');
}

/// Lines joined into paragraphs, split at clause markers and blank lines.
List<ClauseBlock> clauseBlocks(String text) {
  final urdu = isUrdu(text);
  final marker = urdu ? _urMarker : _enMarker;
  final raw = <({String? marker, List<String> lines})>[];
  for (final line in text.replaceAll('\r', '').split('\n')) {
    final t = line.trim();
    if (t.isEmpty) {
      if (raw.isNotEmpty && raw.last.lines.isNotEmpty) raw.add((marker: null, lines: <String>[]));
      continue;
    }
    final m = marker.firstMatch(t);
    if (m != null) {
      raw.add((marker: _cleanMarker(m.group(1)!), lines: [m.group(2)!.trim()]));
    } else if (raw.isEmpty) {
      raw.add((marker: null, lines: [t]));
    } else {
      raw.last.lines.add(t);
    }
  }
  final blocks = <ClauseBlock>[];
  final kept = raw.where((b) => b.lines.isNotEmpty).toList();
  for (var i = 0; i < kept.length; i++) {
    final b = kept[i];
    final body = _join(b.lines);
    final words = body.split(RegExp(r'\s+')).length;
    final topLevel = b.marker != null && RegExp(r'^[\d۰-۹]+$').hasMatch(b.marker!);
    final titleShaped = b.lines.length == 1 && words <= 12 && body.length <= 90 && !_sentenceEnd.hasMatch(body);
    final heading = i + 1 < kept.length &&
        titleShaped &&
        (topLevel || (b.marker == null && !urdu && body.toUpperCase() == body && RegExp(r'[A-Z]{3}').hasMatch(body)));
    blocks.add(ClauseBlock(body, marker: b.marker, heading: heading));
  }
  return blocks;
}

String _join(List<String> lines) {
  final out = StringBuffer();
  for (final l in lines) {
    if (out.isEmpty) {
      out.write(l);
    } else if (out.toString().endsWith('-') && RegExp(r'^[a-z]').hasMatch(l)) {
      out.write(l); // a word broken across lines: "employ-" + "ment"
    } else {
      out.write(' $l');
    }
  }
  return out.toString().replaceAll(RegExp(r'\s{2,}'), ' ');
}

/// The clause's text as one tidy string: paragraphs joined, a line break before each marker.
String tidyClauseText(String text, {bool dropFirstMarker = false}) {
  final blocks = clauseBlocks(text);
  final parts = <String>[];
  for (var i = 0; i < blocks.length; i++) {
    final b = blocks[i];
    final mark = (i == 0 && dropFirstMarker) || b.marker == null ? '' : '${b.marker} ';
    parts.add('$mark${b.text}');
  }
  return parts.join('\n');
}

/// A clause's text for the full-document view, where its number sits in its own column and its section title (if
/// any) is shown above it: both are left out of the text, other markers start their own line.
String paragraphText(String text, String number, {bool hasHeading = false}) {
  var blocks = clauseBlocks(text);
  if (hasHeading) blocks = blocks.where((b) => !b.heading).toList();
  final own = cleanNumber(number);
  final parts = <String>[];
  for (var i = 0; i < blocks.length; i++) {
    final b = blocks[i];
    final mark = b.marker == null || (i == 0 && cleanNumber(b.marker!) == own) ? '' : '${b.marker} ';
    parts.add('$mark${b.text}');
  }
  return parts.join('\n');
}

/// The clause number without a trailing dot ("4.2." -> "4.2").
String cleanNumber(String number) => number.trim().replaceFirst(RegExp(r'[.)]+$'), '');

/// A readable title. The server's title can be just the clause number ("4.2.") when the first "sentence" of the text
/// is the number itself; then the section title or the opening words of the text are used.
String clauseTitle({required String title, required String number, required String original}) {
  final t = title.trim();
  final bare = RegExp(r'^[\s\d۰-۹.()\-:۔]*$').hasMatch(t) ||
      RegExp(r'^\(?(?:[A-Za-z]|[ivxlcIVXLC]{1,5})[.)]?$').hasMatch(t) || // "A.", "(b)", "iv)"
      cleanNumber(t) == cleanNumber(number);
  if (!bare) return t;
  final blocks = clauseBlocks(original);
  final head = blocks.where((b) => b.heading).firstOrNull;
  if (head != null) return head.text;
  final text = blocks.isEmpty ? '' : blocks.first.text;
  return text.isEmpty ? 'Clause ${cleanNumber(number)}' : openingWords(text);
}

/// The first sentence of [text], cut at a word near [max] characters.
String openingWords(String text, {int max = 60}) {
  final first = text.split(RegExp(r'(?<=[.;:])\s')).first;
  if (first.length <= max) return first.replaceFirst(RegExp(r'[.;:]$'), '');
  final cut = first.substring(0, max);
  final space = cut.lastIndexOf(' ');
  return '${(space > max ~/ 2 ? cut.substring(0, space) : cut).trimRight()}…';
}
