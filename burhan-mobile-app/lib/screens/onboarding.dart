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
    ('Add it', 'Scan paper, or upload a PDF or Word file.'),
    ('BURHAN reads it', 'Every clause, checked against Pakistani law.'),
    ('Know what you sign', 'Risks and plain explanations, in English or Urdu.'),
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
                    Align(alignment: Alignment.centerRight, child: LangToggle(urdu: s.urdu, onChanged: s.setUrdu)),
                    const SizedBox(height: 34),
                    Text('Understand any legal document in three steps.', style: T.head(36)),
                    const SizedBox(height: 44),
                    for (var i = 0; i < _steps.length; i++)
                      Padding(
                        padding: const EdgeInsets.only(bottom: 30),
                        child: Row(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            SizedBox(
                                width: 66,
                                child: Fit(Text('${i + 1}', maxLines: 1, style: T.head(56, w: FontWeight.w800).copyWith(height: 0.95)))),
                            Expanded(
                              child: Column(
                                crossAxisAlignment: CrossAxisAlignment.start,
                                children: [
                                  Text(_steps[i].$1, style: T.sans(20, w: FontWeight.w700, ls: -0.3)),
                                  const SizedBox(height: 4),
                                  Text(_steps[i].$2, style: T.sans(17, c: C.muted, h: 1.35)),
                                ],
                              ),
                            ),
                          ],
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
                        const Padding(padding: EdgeInsets.only(top: 1), child: Icon(Icons.lock_outline, size: 18, color: C.muted)),
                        const SizedBox(width: 10),
                        Expanded(
                          child: Text(
                            'Your documents stay encrypted on this phone and are never shared without your permission.',
                            style: T.sans(14.5, c: C.muted, h: 1.35),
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
                  Center(child: Text('Legal information, not legal advice.', style: T.sans(13, c: C.muted))),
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
