import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:provider/provider.dart';

import '../data/api_repository.dart';
import '../state.dart';
import '../theme.dart';
import '../widgets/common.dart';
import 'shell.dart';

// Sign-up and log-in. White rounded fields on the mint page, one green pill button, the switch to the other screen at the bottom.

final _email = RegExp(r'^[^@\s]+@[^@\s]+\.[^@\s]{2,}$');
const _minPassword = 8;

void _openHome(BuildContext context) {
  Navigator.of(context).pushAndRemoveUntil(
    PageRouteBuilder(
      transitionDuration: const Duration(milliseconds: 300),
      pageBuilder: (_, __, ___) => const Shell(),
      transitionsBuilder: (_, a, __, c) => FadeTransition(opacity: a, child: c),
    ),
    (_) => false,
  );
}

void _swap(BuildContext context, Widget screen) {
  Navigator.of(context).pushReplacement(PageRouteBuilder(
    transitionDuration: const Duration(milliseconds: 220),
    pageBuilder: (_, __, ___) => screen,
    transitionsBuilder: (_, a, __, c) => FadeTransition(opacity: a, child: c),
  ));
}

String _message(Object e) => e is ApiException ? e.message : 'Something went wrong. Try again.';

class LoginScreen extends StatefulWidget {
  const LoginScreen({super.key, this.notice});

  /// Shown above the form, e.g. when the session ended on its own.
  final String? notice;
  @override
  State<LoginScreen> createState() => _LoginScreenState();
}

class _LoginScreenState extends State<LoginScreen> {
  final _emailCtl = TextEditingController();
  final _passCtl = TextEditingController();
  final _passFocus = FocusNode();
  String? _emailErr, _passErr, _banner;
  bool _busy = false;

  @override
  void initState() {
    super.initState();
    _banner = widget.notice;
  }

  @override
  void dispose() {
    _emailCtl.dispose();
    _passCtl.dispose();
    _passFocus.dispose();
    super.dispose();
  }

  Future<void> _submit() async {
    final email = _emailCtl.text.trim();
    setState(() {
      _emailErr = _email.hasMatch(email) ? null : 'Enter a valid email address.';
      _passErr = _passCtl.text.isEmpty ? 'Enter your password.' : null;
      _banner = null;
    });
    if (_emailErr != null || _passErr != null) return;
    FocusScope.of(context).unfocus();
    setState(() => _busy = true);
    try {
      await context.read<AppState>().logIn(email: email, password: _passCtl.text);
      TextInput.finishAutofillContext();
      if (mounted) _openHome(context);
    } catch (e) {
      if (!mounted) return;
      final wrong = e is ApiException && e.statusCode == 401;
      setState(() {
        _busy = false;
        _banner = _message(e);
        if (wrong) _passErr = '';
      });
    }
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      body: SafeArea(
        child: AutofillGroup(
          child: FillScroll(
            padding: const EdgeInsets.fromLTRB(24, 48, 24, 20),
            top: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                const FolderLogo(width: 52),
                const SizedBox(height: 22),
                Text('Welcome back', style: T.head(28)),
                const SizedBox(height: 6),
                Text('Log in to see your documents.', style: T.sans(15, c: C.muted, h: 1.4)),
                if (_banner != null) ...[const SizedBox(height: 18), AuthBanner(_banner!)],
                const SizedBox(height: 26),
                AuthField(
                  label: 'Email',
                  controller: _emailCtl,
                  error: _emailErr,
                  keyboard: TextInputType.emailAddress,
                  autofill: const [AutofillHints.email],
                  action: TextInputAction.next,
                  onSubmitted: (_) => _passFocus.requestFocus(),
                  onChanged: (_) => setState(() => _emailErr = null),
                ),
                const SizedBox(height: 16),
                AuthField(
                  label: 'Password',
                  controller: _passCtl,
                  focus: _passFocus,
                  error: _passErr,
                  password: true,
                  autofill: const [AutofillHints.password],
                  action: TextInputAction.done,
                  onSubmitted: (_) => _submit(),
                  onChanged: (_) => setState(() => _passErr = null),
                ),
                const SizedBox(height: 26),
                AuthButton('Log in', busy: _busy, onTap: _submit),
              ],
            ),
            bottom: AuthSwitch('New to BURHAN?', 'Create an account', onTap: () => _swap(context, const SignUpScreen())),
          ),
        ),
      ),
    );
  }
}

class SignUpScreen extends StatefulWidget {
  const SignUpScreen({super.key});
  @override
  State<SignUpScreen> createState() => _SignUpScreenState();
}

class _SignUpScreenState extends State<SignUpScreen> {
  final _nameCtl = TextEditingController();
  final _emailCtl = TextEditingController();
  final _passCtl = TextEditingController();
  final _emailFocus = FocusNode();
  final _passFocus = FocusNode();
  String? _nameErr, _emailErr, _passErr, _termsErr, _banner;
  bool _agreed = false;
  bool _busy = false;

  @override
  void dispose() {
    for (final c in [_nameCtl, _emailCtl, _passCtl]) {
      c.dispose();
    }
    _emailFocus.dispose();
    _passFocus.dispose();
    super.dispose();
  }

  Future<void> _submit() async {
    final name = _nameCtl.text.trim();
    final email = _emailCtl.text.trim();
    setState(() {
      _nameErr = name.isEmpty ? 'Enter your name.' : null;
      _emailErr = _email.hasMatch(email) ? null : 'Enter a valid email address.';
      _passErr = _passCtl.text.length < _minPassword ? 'Use at least $_minPassword characters.' : null;
      _termsErr = _agreed ? null : 'Agree to the terms to continue.';
      _banner = null;
    });
    if (_nameErr != null || _emailErr != null || _passErr != null || _termsErr != null) return;
    FocusScope.of(context).unfocus();
    setState(() => _busy = true);
    try {
      await context.read<AppState>().signUp(name: name, email: email, password: _passCtl.text);
      TextInput.finishAutofillContext();
      if (mounted) _openHome(context);
    } catch (e) {
      if (!mounted) return;
      final taken = e is ApiException && e.statusCode == 409;
      setState(() {
        _busy = false;
        if (taken) {
          _emailErr = _message(e);
        } else {
          _banner = _message(e);
        }
      });
    }
  }

  void _showTerms() {
    showModalBottomSheet<void>(
      context: context,
      backgroundColor: C.bg,
      isScrollControlled: true,
      shape: const RoundedRectangleBorder(borderRadius: BorderRadius.vertical(top: Radius.circular(R.sheet))),
      builder: (ctx) => SafeArea(
        child: SingleChildScrollView(
          padding: const EdgeInsets.fromLTRB(20, 12, 20, 20),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            mainAxisSize: MainAxisSize.min,
            children: [
              Center(child: Container(width: 40, height: 5, decoration: BoxDecoration(color: const Color(0xFFCFCCC5), borderRadius: BorderRadius.circular(3)))),
              const SizedBox(height: 16),
              Text('Terms and privacy', style: T.sans(20, w: FontWeight.w700, ls: -0.3)),
              const SizedBox(height: 14),
              for (final line in const [
                (Icons.gavel_rounded, 'BURHAN gives legal information, not legal advice. For decisions about your case, talk to a lawyer.'),
                (Icons.lock_rounded, 'The documents you upload are stored on the BURHAN server and only your account can open them.'),
                (Icons.delete_rounded, 'You can delete any document, or all of them, from the app at any time.'),
                (Icons.key_rounded, 'Your password is stored only in scrambled form; nobody at BURHAN can read it.'),
              ])
                Padding(
                  padding: const EdgeInsets.only(bottom: 8),
                  child: AppCard(
                    padding: const EdgeInsets.all(14),
                    radius: R.md,
                    child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
                      Icon(line.$1, size: 22, color: C.brand),
                      const SizedBox(width: 12),
                      Expanded(child: Text(line.$2, style: T.sans(13.5, h: 1.45))),
                    ]),
                  ),
                ),
              const SizedBox(height: 8),
              AuthButton('I understand', onTap: () => Navigator.of(ctx).pop()),
            ],
          ),
        ),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final canBack = Navigator.of(context).canPop();
    return Scaffold(
      body: SafeArea(
        child: AutofillGroup(
          child: FillScroll(
            padding: EdgeInsets.fromLTRB(24, canBack ? 4 : 40, 24, 20),
            top: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                if (canBack)
                  Padding(
                    padding: const EdgeInsets.only(bottom: 14),
                    child: Align(
                      alignment: Alignment.centerLeft,
                      child: Transform.translate(offset: const Offset(-12, 0), child: TopIcon(Icons.arrow_back_rounded, onTap: () => Navigator.of(context).maybePop())),
                    ),
                  ),
                Text('Create your account', style: T.head(28)),
                const SizedBox(height: 6),
                Text('Keep your documents safe and open them on any phone.', style: T.sans(15, c: C.muted, h: 1.4)),
                if (_banner != null) ...[const SizedBox(height: 18), AuthBanner(_banner!)],
                const SizedBox(height: 24),
                AuthField(
                  label: 'Full name',
                  controller: _nameCtl,
                  error: _nameErr,
                  keyboard: TextInputType.name,
                  capitalization: TextCapitalization.words,
                  autofill: const [AutofillHints.name],
                  action: TextInputAction.next,
                  onSubmitted: (_) => _emailFocus.requestFocus(),
                  onChanged: (_) => setState(() => _nameErr = null),
                ),
                const SizedBox(height: 16),
                AuthField(
                  label: 'Email',
                  controller: _emailCtl,
                  focus: _emailFocus,
                  error: _emailErr,
                  keyboard: TextInputType.emailAddress,
                  autofill: const [AutofillHints.email],
                  action: TextInputAction.next,
                  onSubmitted: (_) => _passFocus.requestFocus(),
                  onChanged: (_) => setState(() => _emailErr = null),
                ),
                const SizedBox(height: 16),
                AuthField(
                  label: 'Password',
                  controller: _passCtl,
                  focus: _passFocus,
                  error: _passErr,
                  password: true,
                  autofill: const [AutofillHints.newPassword],
                  action: TextInputAction.done,
                  onSubmitted: (_) => _submit(),
                  onChanged: (_) => setState(() => _passErr = null),
                ),
                if (_passCtl.text.isNotEmpty && _passErr == null) ...[
                  const SizedBox(height: 9),
                  PasswordStrength(_passCtl.text),
                ],
                const SizedBox(height: 20),
                Tap(
                  onTap: () => setState(() {
                    _agreed = !_agreed;
                    _termsErr = null;
                  }),
                  child: Row(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      AnimatedContainer(
                        duration: const Duration(milliseconds: 120),
                        width: 22,
                        height: 22,
                        margin: const EdgeInsets.only(top: 0, right: 12),
                        decoration: BoxDecoration(
                          color: _agreed ? C.brand : C.paper,
                          borderRadius: BorderRadius.circular(7),
                          border: Border.all(color: _agreed ? C.brand : (_termsErr != null ? C.red : const Color(0xFFCFCDC7)), width: 1.5),
                        ),
                        child: _agreed ? const Icon(Icons.check, size: 16, color: Colors.white) : null,
                      ),
                      Expanded(
                        child: Text.rich(
                          TextSpan(style: T.sans(14, c: C.muted, h: 1.45), children: [
                            const TextSpan(text: 'I agree to the '),
                            WidgetSpan(alignment: PlaceholderAlignment.baseline, baseline: TextBaseline.alphabetic, child: _InlineLink('Terms and Privacy Policy', size: 14, pad: 0, onTap: _showTerms)),
                          ]),
                        ),
                      ),
                    ],
                  ),
                ),
                if (_termsErr != null) ...[
                  const SizedBox(height: 6),
                  Padding(padding: const EdgeInsets.only(left: 34), child: Text(_termsErr!, style: T.sans(12.5, w: FontWeight.w600, c: C.red))),
                ],
                const SizedBox(height: 24),
                AuthButton('Create account', busy: _busy, onTap: _submit),
              ],
            ),
            bottom: AuthSwitch('Already have an account?', 'Log in', onTap: () => _swap(context, const LoginScreen())),
          ),
        ),
      ),
    );
  }
}

/// A labelled text field: white rounded box, green outline while typing, red outline and message on an error.
class AuthField extends StatefulWidget {
  const AuthField({
    super.key,
    required this.label,
    required this.controller,
    this.focus,
    this.error,
    this.password = false,
    this.keyboard,
    this.capitalization = TextCapitalization.none,
    this.autofill = const [],
    this.action,
    this.onSubmitted,
    this.onChanged,
  });

  final String label;
  final TextEditingController controller;
  final FocusNode? focus;

  /// null: fine. '': outlined red with no message (the banner says why). Otherwise shown under the field.
  final String? error;
  final bool password;
  final TextInputType? keyboard;
  final TextCapitalization capitalization;
  final List<String> autofill;
  final TextInputAction? action;
  final ValueChanged<String>? onSubmitted;
  final ValueChanged<String>? onChanged;

  @override
  State<AuthField> createState() => _AuthFieldState();
}

class _AuthFieldState extends State<AuthField> {
  bool _hidden = true;

  @override
  Widget build(BuildContext context) {
    final bad = widget.error != null;
    OutlineInputBorder border(Color c, double w) =>
        OutlineInputBorder(borderRadius: BorderRadius.circular(R.sm), borderSide: BorderSide(color: c, width: w));
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Text(widget.label, style: T.sans(13, w: FontWeight.w700)),
        const SizedBox(height: 7),
        TextField(
          controller: widget.controller,
          focusNode: widget.focus,
          obscureText: widget.password && _hidden,
          enableSuggestions: !widget.password,
          autocorrect: false,
          keyboardType: widget.keyboard,
          textCapitalization: widget.capitalization,
          autofillHints: widget.autofill,
          textInputAction: widget.action,
          onSubmitted: widget.onSubmitted,
          onChanged: widget.onChanged,
          cursorColor: C.brand,
          style: T.sans(15),
          decoration: InputDecoration(
            isDense: true,
            filled: true,
            fillColor: bad ? const Color(0xFFFFFBFA) : C.paper,
            contentPadding: const EdgeInsets.symmetric(horizontal: 16, vertical: 16),
            enabledBorder: border(bad ? C.red : C.line, bad ? 2 : 1),
            focusedBorder: border(bad ? C.red : C.brand, 2),
            suffixIcon: widget.password
                ? IconButton(
                    onPressed: () => setState(() => _hidden = !_hidden),
                    tooltip: _hidden ? 'Show password' : 'Hide password',
                    icon: Icon(_hidden ? Icons.visibility_off_rounded : Icons.visibility_rounded, size: 20, color: C.faint),
                  )
                : null,
          ),
        ),
        if (bad && widget.error!.isNotEmpty) ...[
          const SizedBox(height: 6),
          Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
            const Padding(padding: EdgeInsets.only(top: 1), child: Icon(Icons.info_rounded, size: 15, color: C.red)),
            const SizedBox(width: 4),
            Expanded(child: Text(widget.error!, style: T.sans(12.5, w: FontWeight.w600, c: C.red, h: 1.35))),
          ]),
        ],
      ],
    );
  }
}

/// Three thin bars and a word: Weak, Good or Strong.
class PasswordStrength extends StatelessWidget {
  const PasswordStrength(this.password, {super.key});
  final String password;

  static int score(String p) {
    if (p.length < _minPassword) return 1;
    var s = 1;
    if (RegExp(r'[A-Za-z]').hasMatch(p) && RegExp(r'\d').hasMatch(p)) s++;
    if (p.length >= 12 || RegExp(r'[^A-Za-z0-9]').hasMatch(p)) s++;
    return s;
  }

  @override
  Widget build(BuildContext context) {
    final s = score(password);
    final (label, color) = switch (s) { 1 => ('Weak', C.red), 2 => ('Good', C.amber), _ => ('Strong', C.green) };
    return Row(children: [
      for (var i = 0; i < 3; i++)
        Expanded(
          child: Container(
            height: 5,
            margin: EdgeInsets.only(right: i < 2 ? 4 : 0),
            decoration: BoxDecoration(color: i < s ? color : C.surface, borderRadius: BorderRadius.circular(999)),
          ),
        ),
      const SizedBox(width: 10),
      Text(label, style: T.sans(12, w: FontWeight.w700, c: color)),
    ]);
  }
}

/// The green pill button; a small spinner while the request runs.
class AuthButton extends StatelessWidget {
  const AuthButton(this.label, {super.key, this.onTap, this.busy = false});
  final String label;
  final VoidCallback? onTap;
  final bool busy;

  @override
  Widget build(BuildContext context) => Tap(
        onTap: busy ? null : onTap,
        child: Container(
          height: 54,
          alignment: Alignment.center,
          decoration: BoxDecoration(color: C.brand, borderRadius: BorderRadius.circular(999)),
          child: busy
              ? const SizedBox(width: 20, height: 20, child: CircularProgressIndicator(strokeWidth: 2, color: Colors.white))
              : Fit(Text(label, maxLines: 1, style: T.sans(16, w: FontWeight.w700, c: Colors.white)), alignment: Alignment.center),
        ),
      );
}

/// A soft coral box with what went wrong.
class AuthBanner extends StatelessWidget {
  const AuthBanner(this.text, {super.key});
  final String text;

  @override
  Widget build(BuildContext context) => Container(
        width: double.infinity,
        padding: const EdgeInsets.fromLTRB(14, 12, 14, 12),
        decoration: BoxDecoration(color: C.redTint, borderRadius: BorderRadius.circular(R.sm)),
        child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
          const Padding(padding: EdgeInsets.only(top: 1), child: Icon(Icons.error_rounded, size: 19, color: C.red)),
          const SizedBox(width: 10),
          Expanded(child: Text(text, style: T.sans(13.5, w: FontWeight.w600, c: C.redInk, h: 1.4))),
        ]),
      );
}

/// "New to BURHAN? Create an account" at the bottom of the screen.
class AuthSwitch extends StatelessWidget {
  const AuthSwitch(this.question, this.action, {super.key, required this.onTap});
  final String question;
  final String action;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) => Padding(
        padding: const EdgeInsets.only(top: 28),
        child: Center(
          child: Wrap(
            alignment: WrapAlignment.center,
            crossAxisAlignment: WrapCrossAlignment.center,
            children: [
              Text('$question ', style: T.sans(14.5, c: C.muted)),
              _InlineLink(action, onTap: onTap),
            ],
          ),
        ),
      );
}

class _InlineLink extends StatelessWidget {
  const _InlineLink(this.text, {required this.onTap, this.size = 14.5, this.pad = 6});
  final String text;
  final VoidCallback onTap;
  final double size;

  /// Extra tap room above and below; none inside a sentence, where it would push the line down.
  final double pad;

  @override
  Widget build(BuildContext context) => Tap(
        onTap: onTap,
        child: Padding(
          padding: EdgeInsets.symmetric(vertical: pad),
          child: Text(
            text,
            style: T.sans(size, w: FontWeight.w700, c: C.brand),
          ),
        ),
      );
}
