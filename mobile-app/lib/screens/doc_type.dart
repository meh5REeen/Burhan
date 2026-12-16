import 'package:flutter/material.dart';
import 'package:provider/provider.dart';
import '../models.dart';
import '../state.dart';
import '../theme.dart';
import '../widgets/common.dart';
import 'analyzing.dart';

class DocTypeScreen extends StatefulWidget {
  const DocTypeScreen({super.key, required this.pages});
  final List<ScanPage> pages;
  @override
  State<DocTypeScreen> createState() => _DocTypeScreenState();
}

class _DocTypeScreenState extends State<DocTypeScreen> {
  static const _opts = [
    (DocKind.employment, 'Employment letter', 'Offer or appointment'),
    (DocKind.nda, 'NDA', 'Confidentiality'),
    (DocKind.agreement, 'Agreement', 'Sale, rental, service'),
    (DocKind.other, 'Other', 'Anything else'),
  ];

  DocKind _kind = DocKind.employment;
  late final TextEditingController _name;
  bool _urdu = false;

  @override
  void initState() {
    super.initState();
    final s = context.read<AppState>();
    _name = TextEditingController(text: s.repo.suggestName(_kind));
    _urdu = s.urdu;
  }

  @override
  void dispose() {
    _name.dispose();
    super.dispose();
  }

  void _pick(DocKind k) {
    final s = context.read<AppState>();
    final untouched = _name.text == s.repo.suggestName(_kind);
    setState(() => _kind = k);
    if (untouched) _name.text = s.repo.suggestName(k);
  }

  void _analyze() {
    final s = context.read<AppState>();
    var name = _name.text.trim().isEmpty ? s.repo.suggestName(_kind) : _name.text.trim();
    // A name that is already used gets a number, so documents of the same type can be told apart.
    final taken = s.docs.map((d) => d.title.toLowerCase()).toSet();
    final base = name;
    for (var n = 2; taken.contains(name.toLowerCase()); n++) {
      name = '$base ($n)';
    }
    final doc = s.createDoc(kind: _kind, name: name, files: widget.pages);
    Navigator.of(context).push(MaterialPageRoute(builder: (_) => AnalyzingScreen(doc: doc)));
  }

  Widget _card(int i) {
    final o = _opts[i];
    final on = _kind == o.$1;
    return Expanded(
      child: Tap(
        onTap: () => _pick(o.$1),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Padding(
              padding: const EdgeInsets.only(left: 12),
              child: Tag(o.$1.tag, color: o.$1.tint, selected: on),
            ),
            Expanded(
              child: Container(
                width: double.infinity,
                constraints: const BoxConstraints(minHeight: 92),
                padding: const EdgeInsets.fromLTRB(16, 14, 12, 12),
                decoration: BoxDecoration(
                  color: o.$1.tint,
                  borderRadius: BorderRadius.circular(14),
                  border: on ? Border.all(color: C.ink, width: 1.8) : Border.all(color: Colors.black.withOpacity(0.04)),
                ),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  mainAxisAlignment: MainAxisAlignment.spaceBetween,
                  children: [
                    Row(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Expanded(child: Text(o.$2, style: T.sans(18, w: FontWeight.w700, ls: -0.3, h: 1.15))),
                        if (on) const Icon(Icons.check_circle, size: 24, color: C.ink),
                      ],
                    ),
                    const SizedBox(height: 6),
                    Text(o.$3, style: T.sans(14, c: C.muted)),
                  ],
                ),
              ),
            ),
          ],
        ),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      body: SafeArea(
        child: Column(
          children: [
            const TopBar(),
            Expanded(
              child: SingleChildScrollView(
                padding: const EdgeInsets.symmetric(horizontal: 24),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text('What kind of document is this?', style: T.head(33)),
                    const SizedBox(height: 22),
                    IntrinsicHeight(
                        child:
                            Row(crossAxisAlignment: CrossAxisAlignment.stretch, children: [_card(0), const SizedBox(width: 10), _card(1)])),
                    const SizedBox(height: 10),
                    IntrinsicHeight(
                        child:
                            Row(crossAxisAlignment: CrossAxisAlignment.stretch, children: [_card(2), const SizedBox(width: 10), _card(3)])),
                    const SizedBox(height: 36),
                    Text('Name', style: T.sans(15, w: FontWeight.w700)),
                    const SizedBox(height: 10),
                    Container(
                      height: 58,
                      padding: const EdgeInsets.symmetric(horizontal: 16),
                      alignment: Alignment.centerLeft,
                      decoration: BoxDecoration(
                        color: Colors.white,
                        borderRadius: BorderRadius.circular(12),
                        border: Border.all(color: const Color(0xFFCFCDC7)),
                      ),
                      child: TextField(
                        controller: _name,
                        style: T.sans(17.5),
                        decoration: const InputDecoration(border: InputBorder.none, isCollapsed: true),
                      ),
                    ),
                    const SizedBox(height: 28),
                    Row(
                      mainAxisAlignment: MainAxisAlignment.spaceBetween,
                      children: [
                        Flexible(child: Text('Explain in', style: T.sans(15.5, w: FontWeight.w700))),
                        const SizedBox(width: 12),
                        LangToggle(urdu: _urdu, onChanged: (v) => setState(() => _urdu = v)),
                      ],
                    ),
                    const SizedBox(height: 20),
                  ],
                ),
              ),
            ),
            Padding(
              padding: const EdgeInsets.fromLTRB(24, 6, 24, 16),
              child: Column(children: [
                Row(children: [
                  const Icon(Icons.lock_outline, size: 18, color: C.muted),
                  const SizedBox(width: 10),
                  Expanded(child: Text('Encrypted on this phone', style: T.sans(14.5, c: C.muted))),
                ]),
                const SizedBox(height: 16),
                BigButton('Analyze', onTap: _analyze),
              ]),
            ),
          ],
        ),
      ),
    );
  }
}
