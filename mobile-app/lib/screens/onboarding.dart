import 'package:flutter/material.dart';
import 'package:provider/provider.dart';
import '../state.dart';
import '../theme.dart';
import '../widgets/common.dart';
import 'auth.dart';
import 'shell.dart';

class OnboardingScreen extends StatelessWidget {
  const OnboardingScreen({super.key});

  static const _steps = [
    (Icons.document_scanner_rounded, C.brandSoft, C.brand, 'Add it', 'Scan paper, or upload a PDF or Word file.'),
    (Icons.manage_search_rounded, C.amberTint, C.amber, 'BURHAN reads it', 'Every clause, checked against Pakistani law.'),
    (Icons.verified_rounded, C.greenTint, C.green, 'Know what you sign', 'A health score, risks and plain explanations in English or Urdu.'),
  ];

  @override
  Widget build(BuildContext context) {
    final s = context.watch<AppState>();
    return Scaffold(
      body: SafeArea(
        child: Column(
          children: [
            Expanded(
              child: FillScroll(
                padding: const EdgeInsets.symmetric(horizontal: 24),
                top: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    const SizedBox(height: 14),
                    Row(
                      mainAxisAlignment: MainAxisAlignment.spaceBetween,
                      children: [
                        const FolderLogo(width: 38),
                        LangToggle(urdu: s.urdu, onChanged: s.setUrdu),
                      ],
                    ),
                    const SizedBox(height: 30),
                    Text('Understand any legal document, calmly.', style: T.head(30)),
                    const SizedBox(height: 26),
                    for (final step in _steps)
                      Padding(
                        padding: const EdgeInsets.only(bottom: 10),
                        child: AppCard(
                          child: Row(
                            crossAxisAlignment: CrossAxisAlignment.start,
                            children: [
                              IconTile(step.$1, bg: step.$2, color: step.$3),
                              const SizedBox(width: 12),
                              Expanded(
                                child: Column(
                                  crossAxisAlignment: CrossAxisAlignment.start,
                                  children: [
                                    Text(step.$4, style: T.sans(16, w: FontWeight.w700)),
                                    const SizedBox(height: 2),
                                    Text(step.$5, style: T.sans(13, c: C.muted, h: 1.45)),
                                  ],
                                ),
                              ),
                            ],
                          ),
                        ),
                      ),
                  ],
                ),
                bottom: Column(
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: [
                    const SizedBox(height: 8),
                    Row(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        const Padding(padding: EdgeInsets.only(top: 1), child: Icon(Icons.lock_rounded, size: 18, color: C.muted)),
                        const SizedBox(width: 10),
                        Expanded(
                          child: Text(
                            'Your documents are encrypted and only your account can open them.',
                            style: T.sans(13, c: C.muted, h: 1.45),
                          ),
                        ),
                      ],
                    ),
                    const SizedBox(height: 8),
                  ],
                ),
              ),
            ),
            // Always on screen, whatever the text size.
            Padding(
              padding: const EdgeInsets.symmetric(horizontal: 24),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  const SizedBox(height: 8),
                  BigButton('Get started', onTap: () async {
                    await s.finishOnboarding();
                    if (!context.mounted) return;
                    Navigator.of(context).pushReplacement(MaterialPageRoute(
                      builder: (_) => s.loggedIn ? const Shell() : const SignUpScreen(),
                    ));
                  }),
                  const SizedBox(height: 12),
                  Center(child: Text('Legal information, not legal advice.', style: T.sans(12.5, c: C.muted))),
                  const SizedBox(height: 14),
                ],
              ),
            ),
          ],
        ),
      ),
    );
  }
}
