import 'package:flutter/cupertino.dart' show CupertinoPageTransitionsBuilder;
import 'package:flutter/material.dart';
import 'package:google_fonts/google_fonts.dart';

class C {
  static const ink = Color(0xFF201C19);
  static const paper = Color(0xFFFFFFFF);
  static const surface = Color(0xFFF2F1ED);
  static const muted = Color(0xFF6B6763);
  static const faint = Color(0xFFB9B6B0);
  static const line = Color(0xFFE4E2DC);
  static const burgundy = Color(0xFF6D2132);
  static const red = Color(0xFFA43F2D);
  static const amber = Color(0xFF8B5914);
  static const green = Color(0xFF4D6943);
  static const greenTint = Color(0xFFE4EAE0);
  static const safe = Color(0xFF7E9A74);
  static const redTint = Color(0xFFF3E0D9);
  static const amberTint = Color(0xFFF1E6D6);
  static const dark = Color(0xFF151412);
  static const darkField = Color(0xFF2A2722);
  static const tabText = Color(0xFF4A4541);
}

class T {
  /// Widget tests set this so text uses the built-in test font instead of downloading Google Fonts.
  static bool offlineFonts = false;

  static TextStyle _plain(double s, FontWeight w, Color c, double? ls, double? h) =>
      TextStyle(fontFamily: 'Roboto', fontSize: s, fontWeight: w, color: c, letterSpacing: ls, height: h);

  static TextStyle sans(double s,
          {FontWeight w = FontWeight.w400, Color c = C.ink, double? ls, double? h}) =>
      offlineFonts
          ? _plain(s, w, c, ls, h)
          : GoogleFonts.inter(fontSize: s, fontWeight: w, color: c, letterSpacing: ls, height: h);

  static TextStyle head(double s, {Color c = C.ink, FontWeight w = FontWeight.w800}) =>
      sans(s, w: w, c: c, ls: -s * 0.035, h: 1.08);

  static TextStyle label({Color c = C.muted, double s = 10.5}) =>
      sans(s, w: FontWeight.w700, c: c, ls: 1.4);

  static TextStyle serif(double s,
          {Color c = C.ink, double h = 1.5, FontWeight w = FontWeight.w400}) =>
      offlineFonts
          ? _plain(s, w, c, null, h)
          : GoogleFonts.tinos(fontSize: s, color: c, height: h, fontWeight: w);

  static TextStyle urdu(double s,
          {Color c = C.ink, FontWeight w = FontWeight.w400, double h = 2.0}) =>
      offlineFonts
          ? _plain(s, w, c, null, h)
          : GoogleFonts.notoNastaliqUrdu(fontSize: s, color: c, fontWeight: w, height: h);
}

ThemeData buildTheme() {
  return ThemeData(
    useMaterial3: true,
    scaffoldBackgroundColor: C.paper,
    colorScheme: ColorScheme.fromSeed(seedColor: C.ink, brightness: Brightness.light).copyWith(
      primary: C.ink,
      surface: C.paper,
    ),
    splashFactory: NoSplash.splashFactory,
    highlightColor: Colors.transparent,
    textSelectionTheme: const TextSelectionThemeData(cursorColor: C.ink),
    pageTransitionsTheme: const PageTransitionsTheme(builders: {
      TargetPlatform.android: CupertinoPageTransitionsBuilder(),
      TargetPlatform.iOS: CupertinoPageTransitionsBuilder(),
    }),
  );
}
