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
    (DocKind.employment, 'Employment letter', 'Offer or appointment', Icons.work_rounded),
    (DocKind.nda, 'NDA', 'Confidentiality', Icons.lock_rounded),
    (DocKind.agreement, 'Agreement', 'Sale, rental, service', Icons.handshake_rounded),
    (DocKind.other, 'Other', 'Anything else', Icons.description_rounded),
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
        child: Container(
          width: double.infinity,
          constraints: const BoxConstraints(minHeight: 112),
          padding: const EdgeInsets.all(14),
          decoration: BoxDecoration(
            color: C.paper,
            borderRadius: BorderRadius.circular(R.md),
            border: on ? Border.all(color: C.brand, width: 2) : null,
          ),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            mainAxisAlignment: MainAxisAlignment.spaceBetween,
            children: [
              Row(
                mainAxisAlignment: MainAxisAlignment.spaceBetween,
                children: [
                  IconTile(o.$4, bg: on ? C.brandSoft : C.surface, color: on ? C.brand : C.ink, size: 34, iconSize: 19),
                  if (on) const Icon(Icons.check_circle_rounded, size: 22, color: C.brand),
                ],
              ),
              const SizedBox(height: 12),
              Text(o.$2, style: T.sans(15, w: FontWeight.w700, h: 1.2)),
              const SizedBox(height: 2),
              Text(o.$3, style: T.sans(12.5, c: C.muted, h: 1.3)),
            ],
          ),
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
                padding: const EdgeInsets.symmetric(horizontal: 20),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text('What kind of document is this?', style: T.head(28)),
                    const SizedBox(height: 18),
                    IntrinsicHeight(
                        child:
                            Row(crossAxisAlignment: CrossAxisAlignment.stretch, children: [_card(0), const SizedBox(width: 10), _card(1)])),
                    const SizedBox(height: 10),
                    IntrinsicHeight(
                        child:
                            Row(crossAxisAlignment: CrossAxisAlignment.stretch, children: [_card(2), const SizedBox(width: 10), _card(3)])),
                    const SizedBox(height: 22),
                    Text('Name', style: T.sans(13, w: FontWeight.w700)),
                    const SizedBox(height: 7),
                    Container(
                      height: 54,
                      padding: const EdgeInsets.symmetric(horizontal: 16),
                      alignment: Alignment.centerLeft,
                      decoration: BoxDecoration(
                        color: C.paper,
                        borderRadius: BorderRadius.circular(R.sm),
                        border: Border.all(color: C.line),
                      ),
                      child: TextField(
                        controller: _name,
                        cursorColor: C.brand,
                        style: T.sans(15),
                        decoration: const InputDecoration(border: InputBorder.none, isCollapsed: true),
                      ),
                    ),
                    const SizedBox(height: 22),
                    Row(
                      mainAxisAlignment: MainAxisAlignment.spaceBetween,
                      children: [
                        Flexible(child: Text('Explain in', style: T.sans(14, w: FontWeight.w700))),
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
              padding: const EdgeInsets.fromLTRB(20, 6, 20, 16),
              child: Column(children: [
                Row(mainAxisAlignment: MainAxisAlignment.center, children: [
                  const Icon(Icons.lock_rounded, size: 16, color: C.muted),
                  const SizedBox(width: 6),
                  Flexible(child: Text('Encrypted and private to your account', textAlign: TextAlign.center, style: T.sans(13, c: C.muted))),
                ]),
                const SizedBox(height: 12),
                BigButton('Analyze document', onTap: _analyze),
              ]),
            ),
          ],
        ),
      ),
    );
  }
}
