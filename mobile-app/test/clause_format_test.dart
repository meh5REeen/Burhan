import 'package:burhan/clause_format.dart';
import 'package:flutter_test/flutter_test.dart';

// Text as OCR returns it for the Employment letter: page line breaks inside sentences, a section title, sub-clauses.
const _ocr = '4.2. The Employer shall register and contribute for the Employee under the Employees\' Old-Age\n'
    'Benefits Act, 1976 (EOBI) and Sindh Employees\' Social Security laws where applicable.\n'
    '5. Confidentiality, Conflict of Interest & Covenants\n'
    '5.1. The Employee shall not, during or after employment, disclose or use for unauthorized purposes\n'
    'any confidential trade secrets of\n'
    'the Employer.';

void main() {
  test('page line breaks are joined, and blocks start at clause markers', () {
    final b = clauseBlocks(_ocr);
    expect(b.map((x) => x.marker), ['4.2', '5', '5.1']);
    expect(b[0].text, startsWith('The Employer shall register'));
    expect(b[0].text, contains('Old-Age Benefits Act'));
    expect(b[2].text, 'The Employee shall not, during or after employment, disclose or use for unauthorized purposes '
        'any confidential trade secrets of the Employer.');
  });

  test('a short numbered line before more text is a section title', () {
    final b = clauseBlocks(_ocr);
    expect([for (final x in b) x.heading], [false, true, false]);
    expect(b[1].text, 'Confidentiality, Conflict of Interest & Covenants');
  });

  test('a year that starts a wrapped line is not a marker', () {
    final b = clauseBlocks('incorporated under the Companies Act,\n2017 of Pakistan, having its office in Karachi.');
    expect(b, hasLength(1));
    expect(b.single.marker, isNull);
  });

  test('lettered items get their own lines', () {
    final b = clauseBlocks('3. Either party may end this agreement.\n(a) Notice must be in writing.\n(b) Notice must be delivered by hand.');
    expect(b.map((x) => x.marker), ['3', '(a)', '(b)']);
    expect(b.first.heading, isFalse);
  });

  test('a title that is only the clause number is replaced', () {
    expect(clauseTitle(title: '4.2.', number: '4.2', original: _ocr.split('\n5.').first),
        'The Employer shall register and contribute for the Employee…');
    expect(clauseTitle(title: '5.1.', number: '5.1', original: _ocr.substring(_ocr.indexOf('5. Conf'))),
        'Confidentiality, Conflict of Interest & Covenants');
    expect(clauseTitle(title: 'Probation', number: '2.1', original: 'anything'), 'Probation');
  });

  test('the full-document view leaves out the clause\'s own number and its section title', () {
    final t = paragraphText(_ocr.substring(_ocr.indexOf('5. Conf')), '5.1', hasHeading: true);
    expect(t, startsWith('The Employee shall not'));
    expect(t, isNot(contains('\n')));
  });

  test('Urdu clause text keeps its own markers', () {
    final b = clauseBlocks('۱۔ کرایہ دار ہر ماہ کرایہ ادا کرے گا\nاور بجلی کا بل بھی\n۲۔ ماہانہ کرایہ پچاس ہزار روپے ہوگا۔');
    expect(b, hasLength(2));
    expect(b.first.text, contains('اور بجلی'));
  });
}
