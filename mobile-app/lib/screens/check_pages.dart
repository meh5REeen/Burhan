import 'package:flutter/material.dart';
import '../models.dart';
import '../services/importer.dart';
import '../theme.dart';
import '../widgets/common.dart';
import 'doc_type.dart';

class CheckPagesScreen extends StatefulWidget {
  const CheckPagesScreen({super.key, required this.pages});
  final List<ScanPage> pages;
  @override
  State<CheckPagesScreen> createState() => _CheckPagesScreenState();
}

class _CheckPagesScreenState extends State<CheckPagesScreen> {
  int _sel = 0;
  bool _enhance = true;
  bool _shadows = false;

  List<ScanPage> get _pages => widget.pages;

  void _delete() {
    if (_pages.isEmpty) return;
    setState(() {
      _pages.removeAt(_sel);
      if (_sel >= _pages.length) _sel = _pages.isEmpty ? 0 : _pages.length - 1;
    });
    if (_pages.isEmpty) Navigator.of(context).pop();
  }

  void _retake() {
    if (_pages.isNotEmpty) _pages.removeAt(_sel);
    Navigator.of(context).pop();
  }

  void _hint(String m) => ScaffoldMessenger.of(context)
    ..hideCurrentSnackBar()
    ..showSnackBar(SnackBar(content: Text(m, style: T.sans(14, c: Colors.white)), backgroundColor: C.ink, behavior: SnackBarBehavior.floating, shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(R.sm))));

  @override
  Widget build(BuildContext context) {
    final sel = _pages.isEmpty ? null : _pages[_sel.clamp(0, _pages.length - 1).toInt()];
    return Scaffold(
      body: SafeArea(
        child: Column(
          children: [
            const TopBar(title: 'Check your pages'),
            Expanded(
              child: SingleChildScrollView(
                padding: const EdgeInsets.fromLTRB(20, 4, 20, 16),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Container(
                      height: 284,
                      width: double.infinity,
                      alignment: Alignment.center,
                      decoration: BoxDecoration(color: C.surface, borderRadius: BorderRadius.circular(R.lg)),
                      child: sel == null ? const SizedBox() : _preview(sel),
                    ),
                    const SizedBox(height: 16),
                    SizedBox(
                      height: 114,
                      child: Row(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Flexible(
                            child: ReorderableListView.builder(
                              scrollDirection: Axis.horizontal,
                              shrinkWrap: true,
                              itemCount: _pages.length,
                              buildDefaultDragHandles: true,
                              proxyDecorator: (child, i, anim) => Transform.rotate(
                                angle: -0.07,
                                child: Material(color: Colors.transparent, elevation: 8, child: child),
                              ),
                              onReorder: (a, b) {
                                setState(() {
                                  if (b > a) b -= 1;
                                  final p = _pages.removeAt(a);
                                  _pages.insert(b, p);
                                  _sel = b;
                                });
                              },
                              itemBuilder: (_, i) => _thumb(i),
                            ),
                          ),
                          Tap(
                            onTap: () => pickPhotos(context),
                            child: Padding(
                              padding: const EdgeInsets.only(top: 0),
                              child: DashedBox(
                                radius: 10,
                                width: 60,
                                height: 74,
                                child: const Center(child: Icon(Icons.add_rounded, size: 26, color: C.muted)),
                              ),
                            ),
                          ),
                        ],
                      ),
                    ),
                    Row(
                      children: [
                        _action(Icons.replay_rounded, 'Retake', _retake),
                        const SizedBox(width: 8),
                        _action(Icons.crop_rounded, 'Crop', () => _hint('Crop is not connected yet.')),
                        const SizedBox(width: 8),
                        _action(Icons.swap_horiz_rounded, 'Reorder', () => _hint('Press and hold a page, then drag it.')),
                        const SizedBox(width: 8),
                        _action(Icons.delete_rounded, 'Delete', _delete, color: C.red),
                      ],
                    ),
                    const SizedBox(height: 12),
                    AppCard(
                      padding: const EdgeInsets.symmetric(horizontal: 16),
                      child: Column(children: [
                        _toggle(Icons.auto_fix_high_rounded, C.brand, 'Auto-enhance', _enhance, (v) => setState(() => _enhance = v)),
                        const Divider(height: 1, thickness: 1, color: C.line),
                        _toggle(Icons.contrast_rounded, C.muted, 'Remove shadows', _shadows, (v) => setState(() => _shadows = v)),
                      ]),
                    ),
                  ],
                ),
              ),
            ),
            Padding(
              padding: const EdgeInsets.fromLTRB(20, 8, 20, 16),
              child: BigButton('Continue', onTap: () {
                Navigator.of(context).push(MaterialPageRoute(builder: (_) => DocTypeScreen(pages: _pages)));
              }),
            ),
          ],
        ),
      ),
    );
  }

  Widget _preview(ScanPage p) {
    if (p.path != null && !p.isFile) {
      return Padding(
        padding: const EdgeInsets.all(14),
        child: PageThumb(p, w: 190, h: 256, fit: BoxFit.contain),
      );
    }
    final name = (p.path ?? '').split(RegExp(r'[\/]')).last;
    return Container(
      width: 212,
      height: 270,
      padding: const EdgeInsets.all(18),
      decoration: BoxDecoration(color: Colors.white, borderRadius: BorderRadius.circular(6), boxShadow: [BoxShadow(color: Colors.black.withOpacity(0.06), blurRadius: 8)]),
      child: Column(
        mainAxisAlignment: MainAxisAlignment.center,
        children: [
          const Icon(Icons.description_rounded, size: 56, color: C.faint),
          const SizedBox(height: 14),
          Text(name, textAlign: TextAlign.center, maxLines: 3, overflow: TextOverflow.ellipsis, style: T.sans(14, c: C.ink)),
        ],
      ),
    );
  }

  Widget _thumb(int i) {
    final on = i == _sel;
    return Padding(
      key: ObjectKey(_pages[i]),
      padding: const EdgeInsets.only(right: 10),
      child: Tap(
        onTap: () => setState(() => _sel = i),
        child: Column(
          children: [
            Container(
              decoration: BoxDecoration(
                borderRadius: BorderRadius.circular(6),
                border: Border.all(color: on ? C.brand : C.line, width: on ? 2 : 1),
              ),
              child: PageThumb(_pages[i], w: 58, h: 72),
            ),
            const SizedBox(height: 6),
            Text('${i + 1}', style: T.sans(13, w: on ? FontWeight.w700 : FontWeight.w400, c: on ? C.brand : C.muted)),
          ],
        ),
      ),
    );
  }

  Widget _action(IconData icon, String label, VoidCallback onTap, {Color color = C.ink}) => Expanded(
        child: Tap(
          onTap: onTap,
          child: Container(
            padding: const EdgeInsets.symmetric(vertical: 12),
            decoration: BoxDecoration(color: C.paper, borderRadius: BorderRadius.circular(R.md)),
            child: Column(children: [
              Icon(icon, size: 24, color: color),
              const SizedBox(height: 6),
              Fit(Text(label, maxLines: 1, style: T.sans(12, w: FontWeight.w700, c: color)), alignment: Alignment.center),
            ]),
          ),
        ),
      );

  Widget _toggle(IconData icon, Color iconColor, String label, bool on, ValueChanged<bool> onChanged) => SizedBox(
        height: 56,
        child: Row(children: [
          Icon(icon, size: 22, color: iconColor),
          const SizedBox(width: 12),
          Expanded(child: Text(label, style: T.sans(15, w: FontWeight.w600))),
          PillSwitch(value: on, onChanged: onChanged),
        ]),
      );
}
