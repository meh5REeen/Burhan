import 'dart:async';
import 'package:flutter/material.dart';
import 'package:provider/provider.dart';
import '../state.dart';
import '../theme.dart';
import '../widgets/common.dart';
import 'auth.dart';
import 'onboarding.dart';
import 'shell.dart';

class SplashScreen extends StatefulWidget {
  const SplashScreen({super.key});
  @override
  State<SplashScreen> createState() => _SplashScreenState();
}

class _SplashScreenState extends State<SplashScreen> with SingleTickerProviderStateMixin {
  // The monogram is already on screen (Android's launch screen draws it in the same place), then the words come in
  // one after another: BURHAN, then برہان, then the tagline.
  late final AnimationController _c = AnimationController(vsync: this, duration: const Duration(milliseconds: 1700));
  Timer? _t;

  @override
  void initState() {
    super.initState();
    _c.forward();
    _t = Timer(const Duration(milliseconds: 2500), () {
      if (!mounted) return;
      final s = context.read<AppState>();
      Navigator.of(context).pushReplacement(PageRouteBuilder(
        transitionDuration: const Duration(milliseconds: 350),
        pageBuilder: (_, __, ___) => !s.onboarded
            ? const OnboardingScreen()
            : s.loggedIn
                ? const Shell()
                : const LoginScreen(),
        transitionsBuilder: (_, a, __, c) => FadeTransition(opacity: a, child: c),
      ));
    });
  }

  @override
  void dispose() {
    _t?.cancel();
    _c.dispose();
    super.dispose();
  }

  // The logo sits exactly where Android's launch screen draws it
  // (android/app/src/main/res/drawable/launch_background.xml: 38dp from the left, centred vertically),
  // so tapping the app icon shows the logo once and the words appear beside it.
  static const _logoW = 64.0, _logoH = _logoW, _left = 38.0;

  /// Fades [child] in while it rises a little, during [from]..[to] of the animation.
  Widget _rise(double from, double to, Widget child) {
    final a = CurvedAnimation(parent: _c, curve: Interval(from, to, curve: Curves.easeOutCubic));
    return FadeTransition(
      opacity: a,
      child: SlideTransition(position: Tween(begin: const Offset(0, 0.35), end: Offset.zero).animate(a), child: child),
    );
  }

  @override
  Widget build(BuildContext context) {
    final mq = MediaQuery.of(context);
    final centre = mq.size.height / 2;
    return Scaffold(
      backgroundColor: Colors.white, // matches Android's launch screen (launch_background.xml)
      body: Stack(
        children: [
          const Positioned(left: _left, top: 0, bottom: 0, child: Center(child: FolderLogo(width: _logoW))),
          Positioned(
            left: _left,
            right: 32,
            top: centre + _logoH / 2 + 22,
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                _rise(0.10, 0.45, Text('BURHAN', maxLines: 1, style: T.sans(34, w: FontWeight.w800, ls: 6, c: C.brand))),
                const SizedBox(height: 14),
                _rise(0.40, 0.75, Text('برہان', style: T.urdu(38, h: 1.6, c: C.brand))),
              ],
            ),
          ),
          Positioned(
            left: _left,
            right: 32,
            bottom: mq.padding.bottom + 32,
            child: _rise(0.70, 1.0, Text('Filing Made Simple.', style: T.sans(16, w: FontWeight.w600, c: C.muted))),
          ),
        ],
      ),
    );
  }
}
