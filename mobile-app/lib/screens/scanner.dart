import 'dart:async';
import 'package:camera/camera.dart';
import 'package:flutter/material.dart';
import 'package:image_picker/image_picker.dart';
import '../models.dart';
import '../theme.dart';
import '../widgets/common.dart';
import 'check_pages.dart';

enum _Phase { finding, holding, saved }

class ScannerScreen extends StatefulWidget {
  const ScannerScreen({super.key});
  @override
  State<ScannerScreen> createState() => _ScannerScreenState();
}

class _ScannerScreenState extends State<ScannerScreen> {
  CameraController? _cam;
  final List<ScanPage> _pages = [];
  _Phase _phase = _Phase.finding;
  Timer? _timer;
  int _flash = 0;

  static const _flashLabels = ['Auto', 'On', 'Off'];
  static const _flashModes = [FlashMode.auto, FlashMode.always, FlashMode.off];

  @override
  void initState() {
    super.initState();
    _initCamera();
    _armHold();
  }

  Future<void> _initCamera() async {
    try {
      final cams = await availableCameras();
      if (cams.isEmpty) return;
      final back = cams.firstWhere((c) => c.lensDirection == CameraLensDirection.back, orElse: () => cams.first);
      final c = CameraController(back, ResolutionPreset.high, enableAudio: false);
      await c.initialize();
      if (!mounted) {
        await c.dispose();
        return;
      }
      await c.setFlashMode(_flashModes[_flash]);
      setState(() => _cam = c);
    } catch (_) {}
  }

  void _armHold() {
    _timer?.cancel();
    _timer = Timer(const Duration(milliseconds: 1600), () {
      if (mounted) setState(() => _phase = _Phase.holding);
    });
  }

  Future<void> _capture() async {
    String? path;
    final c = _cam;
    if (c != null && c.value.isInitialized) {
      try {
        path = (await c.takePicture()).path;
      } catch (_) {}
    }
    if (!mounted) return;
    setState(() {
      _pages.add(ScanPage(path: path));
      _phase = _Phase.saved;
    });
    _timer?.cancel();
    _timer = Timer(const Duration(milliseconds: 1400), () {
      if (!mounted) return;
      setState(() => _phase = _Phase.finding);
      _armHold();
    });
  }

  Future<void> _gallery() async {
    final files = await ImagePicker().pickMultiImage();
    if (files.isEmpty || !mounted) return;
    setState(() => _pages.addAll(files.map((f) => ScanPage(path: f.path))));
  }

  void _cycleFlash() {
    setState(() => _flash = (_flash + 1) % 3);
    _cam?.setFlashMode(_flashModes[_flash]).catchError((_) {});
  }

  void _done() {
    if (_pages.isEmpty) return;
    Navigator.of(context)
        .push(MaterialPageRoute(builder: (_) => CheckPagesScreen(pages: _pages)))
        .then((_) {
      if (mounted) setState(() {});
    });
  }

  @override
  void dispose() {
    _timer?.cancel();
    _cam?.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final n = _pages.length;
    final title = n == 0 ? 'Page 1' : '$n ${n == 1 ? 'page' : 'pages'}';
    return Scaffold(
      backgroundColor: C.dark,
      body: SafeArea(
        child: Column(
          children: [
            SizedBox(
              height: 56,
              child: Row(
                children: [
                  TopIcon(Icons.close_rounded, color: Colors.white, onTap: () => Navigator.of(context).pop()),
                  Expanded(child: Center(child: Text(title, maxLines: 1, overflow: TextOverflow.ellipsis, style: T.sans(16, w: FontWeight.w700, c: Colors.white)))),
                  Tap(
                    onTap: _cycleFlash,
                    child: Padding(
                      padding: const EdgeInsets.fromLTRB(8, 14, 20, 14),
                      child: Row(children: [
                        const Icon(Icons.flash_auto_rounded, size: 22, color: Colors.white),
                        const SizedBox(width: 4),
                        Text(_flashLabels[_flash], style: T.sans(15, w: FontWeight.w600, c: Colors.white)),
                      ]),
                    ),
                  ),
                ],
              ),
            ),
            Expanded(child: _viewport()),
            _bottom(),
          ],
        ),
      ),
    );
  }

  Widget _viewport() {
    final outlined = _phase != _Phase.finding;
    return Container(
      color: C.darkField,
      child: LayoutBuilder(builder: (context, c) {
        final w = c.maxWidth * 0.64;
        final h = (w * 1.32).clamp(0.0, c.maxHeight * 0.82).toDouble();
        final cam = _cam;
        return Stack(
          fit: StackFit.expand,
          children: [
            if (cam != null && cam.value.isInitialized)
              ClipRect(
                child: OverflowBox(
                  alignment: Alignment.center,
                  child: FittedBox(
                    fit: BoxFit.cover,
                    child: SizedBox(
                      width: cam.value.previewSize?.height ?? c.maxWidth,
                      height: cam.value.previewSize?.width ?? c.maxHeight,
                      child: CameraPreview(cam),
                    ),
                  ),
                ),
              ),
            Center(
              child: Transform.rotate(
                angle: _phase == _Phase.finding ? -0.07 : -0.012,
                child: SizedBox(
                  width: w,
                  height: h,
                  child: Stack(
                    clipBehavior: Clip.none,
                    children: [
                      if (cam == null)
                        Positioned.fill(
                          child: SamplePaper(
                            title: 'No camera available',
                            subtitle: 'Use Photos or File instead',
                          ),
                        ),
                      if (outlined) ...[
                        Positioned.fill(
                          child: IgnorePointer(
                            child: DecoratedBox(decoration: BoxDecoration(border: Border.all(color: _phase == _Phase.saved ? const Color(0xFF6FD3BF) : Colors.white, width: _phase == _Phase.saved ? 3 : 2))),
                          ),
                        ),
                        for (final a in const [Alignment.topLeft, Alignment.topRight, Alignment.bottomLeft, Alignment.bottomRight])
                          Align(
                            alignment: a,
                            child: FractionalTranslation(
                              translation: Offset(a.x * 0.5, a.y * 0.5),
                              child: Container(
                                width: 14,
                                height: 14,
                                decoration: BoxDecoration(
                                  color: Colors.white,
                                  shape: BoxShape.circle,
                                  boxShadow: [BoxShadow(color: Colors.black.withOpacity(0.4), blurRadius: 3)],
                                ),
                              ),
                            ),
                          ),
                      ],
                    ],
                  ),
                ),
              ),
            ),
            if (_phase == _Phase.finding) Positioned.fill(child: CustomPaint(painter: _Brackets())),
            Positioned(
              top: 18,
              left: 0,
              right: 0,
              child: Center(child: _pill()),
            ),
          ],
        );
      }),
    );
  }

  Widget _pill() {
    Widget lead;
    String text;
    switch (_phase) {
      case _Phase.finding:
        lead = const SizedBox(width: 16, height: 16, child: CircularProgressIndicator(strokeWidth: 2, color: Colors.white));
        text = 'Finding the edges';
      case _Phase.holding:
        lead = const SizedBox(width: 16, height: 16, child: CircularProgressIndicator(strokeWidth: 2, color: Colors.white));
        text = 'Hold still';
      case _Phase.saved:
        lead = const Icon(Icons.check_circle_rounded, size: 18, color: Colors.white);
        text = 'Page ${_pages.length} saved';
    }
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 10),
      decoration: BoxDecoration(color: _phase == _Phase.saved ? C.green : C.dark.withOpacity(0.88), borderRadius: BorderRadius.circular(999)),
      child: Row(mainAxisSize: MainAxisSize.min, children: [
        lead,
        const SizedBox(width: 9),
        Text(text, style: T.sans(14, w: FontWeight.w700, c: Colors.white)),
      ]),
    );
  }

  Widget _bottom() => Container(
        color: C.dark,
        padding: const EdgeInsets.only(bottom: 14),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            SizedBox(
              height: 86,
              child: _pages.isEmpty
                  ? Center(child: Text('Captured pages appear here', style: T.sans(13.5, c: const Color(0xFF8E9399))))
                  : ListView.builder(
                      scrollDirection: Axis.horizontal,
                      padding: const EdgeInsets.symmetric(horizontal: 24, vertical: 8),
                      itemCount: _pages.length,
                      itemBuilder: (_, i) {
                        final last = i == _pages.length - 1;
                        return Padding(
                          padding: const EdgeInsets.only(right: 10),
                          child: Column(children: [
                            Container(
                              decoration: BoxDecoration(
                                borderRadius: BorderRadius.circular(6),
                                border: Border.all(color: last ? Colors.white : Colors.transparent, width: 2),
                              ),
                              child: PageThumb(_pages[i], w: 36, h: 44),
                            ),
                            const SizedBox(height: 3),
                            Text('${i + 1}', style: T.sans(11, w: last ? FontWeight.w700 : FontWeight.w400, c: last ? Colors.white : const Color(0xFF9A958F))),
                          ]),
                        );
                      },
                    ),
            ),
            SizedBox(
              height: 92,
              child: Row(
                children: [
                  Expanded(
                    child: Align(
                      alignment: Alignment.centerLeft,
                      child: Tap(
                        onTap: _gallery,
                        child: Padding(
                          padding: const EdgeInsets.fromLTRB(24, 16, 16, 16),
                          child: Container(
                            width: 44,
                            height: 44,
                            decoration: BoxDecoration(color: Colors.white.withOpacity(0.12), shape: BoxShape.circle),
                            child: const Icon(Icons.photo_library_rounded, color: Colors.white, size: 22),
                          ),
                        ),
                      ),
                    ),
                  ),
                  Tap(
                    onTap: _capture,
                    child: Container(
                      width: 80,
                      height: 80,
                      padding: const EdgeInsets.all(5),
                      decoration: BoxDecoration(shape: BoxShape.circle, border: Border.all(color: Colors.white, width: 4)),
                      child: Container(decoration: const BoxDecoration(color: Colors.white, shape: BoxShape.circle)),
                    ),
                  ),
                  Expanded(
                    child: Align(
                      alignment: Alignment.centerRight,
                      child: Padding(
                        padding: const EdgeInsets.only(right: 20),
                        child: Tap(
                          onTap: _done,
                          child: _pages.isEmpty
                              ? Padding(
                                  padding: const EdgeInsets.all(12),
                                  child: Text('Done', style: T.sans(16, w: FontWeight.w700, c: const Color(0xFF5D6268))),
                                )
                              : Container(
                                  padding: const EdgeInsets.symmetric(horizontal: 18, vertical: 14),
                                  decoration: BoxDecoration(color: Colors.white, borderRadius: BorderRadius.circular(999)),
                                  child: Text.rich(TextSpan(children: [
                                    TextSpan(text: 'Done', style: T.sans(15, w: FontWeight.w700)),
                                    TextSpan(text: '  ·  ${_pages.length}', style: T.sans(15, c: C.muted)),
                                  ])),
                                ),
                        ),
                      ),
                    ),
                  ),
                ],
              ),
            ),
          ],
        ),
      );
}

class _Brackets extends CustomPainter {
  @override
  void paint(Canvas canvas, Size s) {
    final p = Paint()
      ..color = Colors.white.withOpacity(0.9)
      ..style = PaintingStyle.stroke
      ..strokeWidth = 2.5;
    const l = 30.0;
    final r = Rect.fromLTRB(32, 56, s.width - 32, s.height - 44);
    final path = Path()
      ..moveTo(r.left, r.top + l)..lineTo(r.left, r.top)..lineTo(r.left + l, r.top)
      ..moveTo(r.right - l, r.top)..lineTo(r.right, r.top)..lineTo(r.right, r.top + l)
      ..moveTo(r.left, r.bottom - l)..lineTo(r.left, r.bottom)..lineTo(r.left + l, r.bottom)
      ..moveTo(r.right - l, r.bottom)..lineTo(r.right, r.bottom)..lineTo(r.right, r.bottom - l);
    canvas.drawPath(path, p);
  }

  @override
  bool shouldRepaint(covariant CustomPainter old) => false;
}
