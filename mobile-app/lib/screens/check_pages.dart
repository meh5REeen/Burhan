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
    ..showSnackBar(SnackBar(content: Text(m, style: T.sans(14, c: Colors.white)), backgroundColor: C.ink));

  @override
  Widget build(BuildContext context) {
    final sel = _pages.isEmpty ? null : _pages[_sel.clamp(0, _pages.length - 1).toInt()];
    return Scaffold(
      body: SafeArea(
        child: Column(
          children: [
            const TopBar(),
            Expanded(
              child: SingleChildScrollView(
                padding: const EdgeInsets.fromLTRB(16, 0, 16, 16),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Padding(
                      padding: const EdgeInsets.only(left: 8, bottom: 14),
                      child: Text('Check your pages', style: T.head(33)),
                    ),
                    Container(
                      height: 284,
                      width: double.infinity,
                      alignment: Alignment.center,
                      decoration: BoxDecoration(color: C.surface, borderRadius: BorderRadius.circular(16)),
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
                                radius: 6,
                                width: 60,
                                height: 74,
                                child: const Center(child: Icon(Icons.add, size: 26)),
                              ),
                            ),
                          ),
                        ],
                      ),
                    ),
                    Row(
                      children: [
                        _action(Icons.replay, 'Retake', _retake),
                        _action(Icons.crop, 'Crop', () => _hint('Crop is not connected yet.')),
                        _action(Icons.drag_indicator, 'Reorder', () => _hint('Press and hold a page, then drag it.')),
                        _action(Icons.delete_outline, 'Delete', _delete, color: C.red),
                      ],
                    ),
                    const SizedBox(height: 18),
                    Row(
                      children: [
                        Expanded(child: _toggle(Icons.auto_fix_high, 'Auto-enhance', _enhance, () => setState(() => _enhance = !_enhance))),
                        const SizedBox(width: 10),
                        Expanded(child: _toggle(Icons.contrast, 'Remove shadows', _shadows, () => setState(() => _shadows = !_shadows))),
                      ],
                    ),
                  ],
                ),
              ),
            ),
            Padding(
              padding: const EdgeInsets.fromLTRB(16, 8, 16, 16),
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
      decoration: BoxDecoration(color: Colors.white, boxShadow: [BoxShadow(color: Colors.black.withOpacity(0.06), blurRadius: 8)]),
      child: Column(
        mainAxisAlignment: MainAxisAlignment.center,
        children: [
          const Icon(Icons.description_outlined, size: 56, color: C.muted),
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
                border: Border.all(color: on ? C.ink : C.line, width: on ? 2 : 1),
              ),
              child: PageThumb(_pages[i], w: 58, h: 72),
            ),
            const SizedBox(height: 6),
            Text('${i + 1}', style: T.sans(13, w: on ? FontWeight.w700 : FontWeight.w400, c: on ? C.ink : C.muted)),
          ],
        ),
      ),
    );
  }

  Widget _action(IconData icon, String label, VoidCallback onTap, {Color color = C.ink}) => Expanded(
        child: Tap(
          onTap: onTap,
          child: Padding(
            padding: const EdgeInsets.symmetric(vertical: 8),
            child: Column(children: [
              Icon(icon, size: 26, color: color),
              const SizedBox(height: 6),
              Fit(Text(label, maxLines: 1, style: T.sans(14, w: FontWeight.w600, c: color)), alignment: Alignment.center),
            ]),
          ),
        ),
      );

  Widget _toggle(IconData icon, String label, bool on, VoidCallback onTap) => Tap(
        onTap: onTap,
        child: Container(
          height: 74,
          padding: const EdgeInsets.symmetric(horizontal: 14),
          decoration: BoxDecoration(color: on ? C.ink : C.surface, borderRadius: BorderRadius.circular(12)),
          child: Row(children: [
            Icon(icon, size: 22, color: on ? Colors.white : C.ink),
            const SizedBox(width: 10),
            Expanded(
              child: Text(label, style: T.sans(15.5, w: FontWeight.w700, c: on ? Colors.white : C.ink, h: 1.15)),
            ),
            on
                ? Container(width: 9, height: 9, decoration: const BoxDecoration(color: Colors.white, shape: BoxShape.circle))
                : Container(width: 10, height: 10, decoration: BoxDecoration(shape: BoxShape.circle, border: Border.all(color: C.faint, width: 1.5))),
          ]),
        ),
      );
}
