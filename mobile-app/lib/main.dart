import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:provider/provider.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'app.dart';
import 'data/api_repository.dart';
import 'state.dart';

Future<void> main() async {
  WidgetsFlutterBinding.ensureInitialized();
  SystemChrome.setSystemUIOverlayStyle(const SystemUiOverlayStyle(
    statusBarColor: Colors.transparent,
    statusBarIconBrightness: Brightness.dark,
    statusBarBrightness: Brightness.light,
  ));
  final prefs = await SharedPreferences.getInstance();
  final state = AppState(prefs, ApiRepository(deviceId: ensureDeviceId(prefs)));
  state.onSessionEnded = (notice) => showLogin(notice: notice);
  // Preferences load first (synchronously); documents load from the server in the background.
  unawaited(state.init());
  runApp(ChangeNotifierProvider.value(value: state, child: const BurhanApp()));
}
