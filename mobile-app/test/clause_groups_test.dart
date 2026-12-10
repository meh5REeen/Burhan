import 'package:burhan/clause_format.dart';
import 'package:burhan/clause_groups.dart';
import 'package:burhan/models.dart';
import 'package:flutter_test/flutter_test.dart';

Clause _c(String number, String text, {bool numbered = true, String? title}) => Clause(
      number: number,
      ref: numbered ? number : 'D_C$number',
      title: clauseTitle(title: title ?? number, number: number, original: text),
      summary: '',
      original: text,
    );

final _letter = [
  _c('1', 'EMPLOYMENT AGREEMENT\nThis Employment Agreement is executed at Karachi.', numbered: false, title: 'EMPLOYMENT AGREEMENT'),
  _c('2', 'A. The Employer is engaged in the business of import and export.', numbered: false, title: 'A.'),
  _c('1.1', '1. Engagement & Remuneration\n1.1. The Employer hereby engages the Employee.', title: 'Engagement & Remuneration'),
  _c('1.2', '1.2. The Employee shall receive a gross monthly salary of PKR 110,000.'),
  _c('5.1', '5. Confidentiality & Covenants\n5.1. The Employee shall not disclose trade secrets.', title: 'Confidentiality & Covenants'),
  _c('5.2', '5.2. The Employee shall not hold a competing interest.'),
  _c('9', 'IN WITNESS WHEREOF THE PARTIES HEREUNTO SET THEIR HANDS', numbered: false, title: 'IN WITNESS WHEREOF'),
];

void main() {
  test('clauses are grouped into opening, numbered sections and closing', () {
    final g = groupClauses(_letter);
    expect(g.map((x) => x.label), ['OPENING', '1 · Engagement & Remuneration', '5 · Confidentiality & Covenants', 'SIGNATURES & CLOSING']);
    expect(g.map((x) => x.clauses.length), [2, 2, 2, 1]);
  });

  test('badges show real numbers and recital letters, never a position number', () {
    expect(badgeOf(_letter[0]), '');
    expect(badgeOf(_letter[1]), 'A');
    expect(badgeOf(_letter[3]), '1.2');
  });

  test('a title that is only a recital letter is replaced by the opening words', () {
    expect(_letter[1].title, 'The Employer is engaged in the business of import and…');
  });

  test('the first clause of a section does not repeat the section title', () {
    final g = groupClauses(_letter)[1];
    expect(rowTitle(g.clauses.first, g.label), 'The Employer hereby engages the Employee');
    expect(rowTitle(g.clauses.last, g.label), _letter[3].title);
  });

  test('a flat numbered list stays one group without a label', () {
    final flat = [_c('1', '1. Rent is due monthly.'), _c('2', '2. Deposit is refundable.')];
    final g = groupClauses(flat);
    expect(g, hasLength(1));
    expect(g.single.label, isNull);
  });
}
