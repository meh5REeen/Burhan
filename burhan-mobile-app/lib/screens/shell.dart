import 'package:flutter/material.dart';
import 'package:provider/provider.dart';
import '../state.dart';
import '../widgets/common.dart';
import 'ask.dart';
import 'documents.dart';
import 'home.dart';
import 'settings.dart';

class Shell extends StatelessWidget {
  const Shell({super.key});

  @override
  Widget build(BuildContext context) {
    final s = context.watch<AppState>();
    return Scaffold(
      body: IndexedStack(
        index: s.tab,
        children: const [HomeScreen(), DocumentsScreen(), AskScreen(), SettingsScreen()],
      ),
      bottomNavigationBar: AppBottomNav(index: s.tab, onTap: s.setTab),
    );
  }
}
