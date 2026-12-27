import 'dart:convert';
import 'dart:io';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:path_provider/path_provider.dart';
import 'phoenix_api.dart';
import 'phoenix_theme.dart';
import 'vault.dart';
import 'build_identity.dart';
import 'time_page.dart';
import 'offline_page.dart';
import 'unit_page.dart';
import 'guide_page.dart';
import 'signup_page.dart';
import 'mini_page.dart';

void main() => runApp(const PhoenixApp());

class PhoenixApp extends StatelessWidget {
  const PhoenixApp({super.key});
  @override
  Widget build(BuildContext context) => MaterialApp(
    title: 'Phoenix',
    debugShowCheckedModeBanner: false,
    theme: PhoenixTheme.dark,
    home: const Directionality(textDirection: TextDirection.rtl, child: PhoenixHome()),
  );
}

class PhoenixHome extends StatefulWidget {
  const PhoenixHome({super.key, this.storage, this.vaultCodec, this.pickBackup});
  final LocalVaultFile? storage;
  final VaultCodec? vaultCodec;
  final Future<Uint8List?> Function()? pickBackup;
  @override
  State<PhoenixHome> createState() => _PhoenixHomeState();
}

class _PhoenixHomeState extends State<PhoenixHome> with WidgetsBindingObserver {
  final endpoint = TextEditingController();
  final email = TextEditingController();
  final password = TextEditingController();
  final phrase = TextEditingController();
  final note = TextEditingController();
  final tx = TextEditingController();
  final signature = TextEditingController();
  late final codec = widget.vaultCodec ?? VaultCodec();
  PhoenixApi? api;
  String plan = 'monthly';
  String? claim;
  String status = 'آماده';
  bool busy = false;

  int generation = 0;
  int pickerGeneration = 0;
  bool dirty = false;
  bool foreground = true;
  String? selected;
  static const locked = 'خزانه قفل شد.';
  static const draftWarning = 'ابتدا پیش‌نویس را ذخیره یا پاک کنید.';

  bool current(int id) => mounted && foreground && generation == id;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    foreground = state == AppLifecycleState.resumed;
    if (!foreground) clearVault();
  }

  void clearVault({bool manual = false}) {
    final discarded = dirty;
    final visible = note.text.isNotEmpty || phrase.text.isNotEmpty;
    generation++;
    if (manual) pickerGeneration++;
    phrase.clear();
    note.clear();
    dirty = false;
    selected = null;
    setState(() {
      if (manual || visible) {
        status = discarded ? 'خزانه قفل و پیش‌نویس ذخیره‌نشده پاک شد.' : locked;
      }
    });
  }

  Future<void> lockVault() async {
    final id = generation;
    if (dirty && !await confirm('پیش‌نویس ذخیره نشده است. پاک شود و خزانه قفل شود؟')) return;
    if (current(id)) clearVault(manual: true);
  }

  // The Android system picker may pause the app. Its result alone never authorizes a write.
  Future<String> selectBackup() async {
    if (dirty) return draftWarning;
    clearVault(manual: true);
    final ticket = pickerGeneration;
    final bytes = await (widget.pickBackup?.call() ??
        const MethodChannel('phoenix/mini').invokeMethod<Uint8List>('restoreVault'));
    if (!mounted || ticket != pickerGeneration || bytes == null) return 'لغو شد.';
    if (bytes.isEmpty || bytes.length > VaultCodec.maxBytes) return 'فایل نامعتبر است.';
    selected = ascii.decode(bytes);
    return 'عبارت عبور را وارد کنید و ادامهٔ بازیابی را بزنید.';
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    generation++;
    selected = null;
    for (final c in [endpoint,email,password,phrase,note,tx,signature]) {
      c.dispose();
    }
    api?.signOut();
    super.dispose();
  }

  Future<void> perform(Future<String> Function() work) async {
    if (busy) return;
    setState(() { busy = true; status = 'در حال انجام…'; });
    try {
      final message = await work();
      if (mounted) setState(() => status = message);
    } on VaultBusy {
      if (mounted) setState(() => status = 'خزانه در حال استفاده است. پیش از تلاش دوباره آخرین نسخه را بررسی کنید.');
    } on VaultDestinationChanged {
      if (mounted) setState(() => status = 'ذخیره متوقف شد. خزانه تغییر کرده است. آخرین نسخه را بررسی کنید.');
    } on ApiException catch (e) {
      if (mounted) setState(() => status = 'خطای سرور (${e.status})');
    } catch (_) {
      if (mounted) setState(() => status = 'عملیات انجام نشد. تنظیمات، عبارت عبور یا اتصال را بررسی کنید.');
    } finally {
      if (mounted) {
        setState(() => busy = false);
        ScaffoldMessenger.of(context)
          ..removeCurrentSnackBar()
          ..showSnackBar(SnackBar(content: Text(status)));
      }
    }
  }

  Future<bool> confirm(String message) async =>
    await showDialog<bool>(context: context, builder: (context) => AlertDialog(
      title: const Text('تأیید کاربر'), content: Text(message),
      actions: [TextButton(onPressed: () => Navigator.pop(context,false), child: const Text('لغو')),
        FilledButton(onPressed: () => Navigator.pop(context,true), child: const Text('تأیید'))],
    )) == true;

  PhoenixApi get connected => api ?? (throw StateError('Login required'));
  Future<LocalVaultFile> vaultFile() async {
    if (widget.storage != null) return widget.storage!;
    final dir = await getApplicationSupportDirectory();
    return LocalVaultFile(File('${dir.path}${Platform.pathSeparator}phoenix-vault.enc'));
  }

  Future<void> verifiedSignup() async {
    password.clear();
    final next = await Navigator.of(context).push<PhoenixApi>(
      MaterialPageRoute(builder: (_) => SignupPage(server: endpoint.text, email: email.text)));
    if (next == null) return;
    if (!mounted) {
      next.signOut();
      return;
    }
    setState(() {
      api?.signOut();
      api = next;
      endpoint.text = next.base.toString();
      email.clear();
      claim = null;
      status = 'ثبت‌نام و ورود موفق / Signed in';
    });
  }

  Future<String> signIn(bool register) async {
    final next = PhoenixApi(endpoint.text);
    await next.authenticate(email.text, password.text, register: register);
    api?.signOut();
    api = next;
    password.clear();
    claim = null;
    return 'ورود موفق';
  }

  Future<String> saveNote() async {
    final id = generation;
    if (!current(id)) return locked;
    if (note.text.trim().isEmpty) return 'ابتدا یادداشت محلی را وارد کنید.';
    if (phrase.text.trim().isEmpty) return 'عبارت عبور خزانه را وارد کنید.';
    final file = await vaultFile();
    final existing = await file.read();
    if (!current(id)) return locked;
    final state = existing == null ? <String,dynamic>{'preferences': {}, 'facts': [], 'history': []}
      : await codec.decrypt(existing, phrase.text);
    if (!current(id)) return locked;
    final history = List<dynamic>.from(state['history'] as List? ?? const []);
    history.add({'role':'user','content':note.text,'timestamp':DateTime.now().toUtc().toIso8601String()});
    state['history'] = history;
    state['updated_at'] = DateTime.now().toUtc().toIso8601String();
    final encrypted = await codec.encrypt(state, phrase.text);
    if (!current(id)) return locked;
    await file.write(encrypted, active: () => current(id), versionGuard: (previous: existing,));
    if (!current(id)) return locked;
    dirty = false;
    note.clear();
    return 'یادداشت در دستگاه رمزنگاری شد.';
  }

  Future<String> loadNote() async {
    final id = generation;
    if (!current(id)) return locked;
    if (dirty) return draftWarning;
    final blob = await (await vaultFile()).read();
    if (blob == null) return 'هنوز خزانه‌ای ذخیره نشده است.';
    if (!current(id)) return locked;
    final state = await codec.decrypt(blob, phrase.text);
    if (!current(id)) return locked;
    note.clear();
    final history = state['history'];
    if (history is List && history.isNotEmpty && history.last is Map) {
      note.text = (history.last['content'] ?? '').toString();
    }
    return 'آخرین یادداشت به‌صورت محلی بازیابی شد.';
  }

  Future<String> portable(bool restore) async {
    final id = generation;
    if (!current(id)) return locked;
    if (dirty) return draftWarning;
    const channel = MethodChannel('phoenix/mini');
    const cancelled = 'لغو شد.';
    final password = phrase.text;
    phrase.clear();
    try {
      if (password.trim().isEmpty) return 'عبارت عبور خزانه را وارد کنید.';
      final local = await vaultFile();
      String? blob;
      if (!restore) {
        blob = await local.read();
        if (blob == null) return 'خزانه‌ای وجود ندارد.';
        await verifyPortable(blob, password);
      }
      if (!current(id)) return locked;
      if (restore && (Platform.isAndroid || widget.pickBackup != null)) {
        if (selected == null) return cancelled;
        blob = selected;
      } else if (Platform.isAndroid) {
        final bytes = await channel.invokeMethod<Uint8List>(
            'saveVault', ascii.encode(blob!));
        if (bytes == null) return cancelled;

      } else {
        var path = '';
        final chosen = await showDialog<String>(context: context, builder: (ctx) => AlertDialog(
          title: Text(restore ? 'مسیر فایل بکاپ' : 'مسیر فایل جدید'),
          content: TextField(autofocus: true, onChanged: (s) => path = s,
            textDirection: TextDirection.ltr,
            decoration: const InputDecoration(hintText: r'C:\Backups\phoenix.enc')),
          actions: [
            TextButton(onPressed: () => Navigator.pop(ctx), child: const Text('لغو')),
            FilledButton(onPressed: () => Navigator.pop(ctx, path), child: const Text('ادامه')),
          ],
        ));
        if (!current(id)) return locked;
        if (chosen == null) return cancelled;
        if (!RegExp(r'^[A-Za-z]:[\\/]').hasMatch(chosen) ||
            chosen.substring(2).contains(':') || !chosen.endsWith('.enc')) {
          return 'مسیر کامل محلی با پسوند .enc لازم است.';
        }
        final file = File(chosen);
        if (restore) {
          blob = await LocalVaultFile(file).read();
        } else {
          await file.create(exclusive: true);
          await file.writeAsString(blob!, flush: true);
        }
      }
      if (!restore) return 'نسخهٔ رمزگذاری‌شده ذخیره شد.';
      if (!current(id)) return locked;
      selected = null;
      final ok = await restorePortable(local, blob!, password, () async =>
          current(id) && await confirm('کل خزانه فعلی با این نسخه جایگزین شود؟'),
          active: () => current(id));
      if (!ok) return cancelled;
      if (current(id)) note.clear();
      return 'خزانه بازیابی شد. برای خواندن، عبارت عبور را دوباره وارد کنید.';
    } on VaultBusy {
      rethrow;
    } on VaultDestinationChanged {
      return 'بازیابی متوقف شد. خزانه تغییر کرده است. پیش از تلاش دوباره آخرین نسخه را بررسی کنید.';
    } catch (_) {
      return 'عملیات فایل ناموفق بود. عبارت، فایل v2 و مسیر را بررسی کنید. خروجی باید فایل تازه باشد.';
    }
  }

  Future<String> uploadBackup() async {
    final id = generation;
    if (!current(id)) return locked;
    final blob = await (await vaultFile()).read();
    if (blob == null) return 'ابتدا خزانه محلی بسازید.';
    if (!current(id)) return locked;
    await codec.decrypt(blob, phrase.text);
    if (!current(id)) return locked;
    String? previous;
    try {
      final remote = await connected.backup();
      final hash = remote['state_hash'];
      if (hash is! String) throw const FormatException('Invalid backup version');
      previous = hash;
    } on ApiException catch(e) {
      if (e.status != 404) rethrow;
    }
    if (!current(id) || !await confirm('فقط بسته رمزنگاری‌شده به سرور ارسال می‌شود. ${previous != null ? "نسخهٔ فعلی بکاپ جایگزین خواهد شد." : ""}')) return 'لغو شد.';
    final hash = await codec.fingerprint(blob);
    if (!current(id)) return locked;
    await connected.upload(blob, hash, previous);
    return 'بکاپ رمزنگاری‌شده ارسال شد.';
  }

  Future<String> restoreBackup() async {
    final id = generation;
    if (!current(id)) return locked;
    if (dirty) return draftWarning;
    final remote = await connected.backup();
    final blob = remote['encrypted_blob'];
    if (blob is! String || await codec.fingerprint(blob) != remote['state_hash']) {
      throw const FormatException('Backup hash mismatch');
    }
    if (!current(id)) return locked;
    validateRecoveryState(await codec.decrypt(blob, phrase.text));
    if (!current(id) || !await confirm('بکاپ تأییدشده جایگزین نسخهٔ محلی می‌شود.')) return 'لغو شد.';
    if (!current(id)) return locked;
    await (await vaultFile()).write(blob, active: () => current(id));
    if (current(id)) note.clear();
    return 'بکاپ روی دستگاه بازیابی شد.';
  }

  Future<String> requestClaim() async {
    claim = await connected.claimMessage(tx.text.trim(), plan);
    return 'پیام را در کیف پول خود بررسی و امضا کنید.';
  }

  Future<String> verifyClaim() async {
    if (claim == null || !mounted || !await confirm('ثبت این ادعای پرداخت برای حساب واردشده؟')) return 'لغو شد.';
    await connected.verifyPayment(tx.text.trim(), plan, signature.text.trim());
    signature.clear();
    claim = null;
    return 'سرور ادعای پرداخت را پذیرفت.';
  }

  Widget field(TextEditingController controller, String label, {bool secret = false, int lines = 1}) =>
    Padding(padding: const EdgeInsets.only(bottom: 12), child: TextField(
      key: controller == note || controller == phrase ? ValueKey((controller == note, generation)) : null,
      onChanged: controller == note ? (text) => dirty = text.isNotEmpty : null,
      controller: controller, enableIMEPersonalizedLearning: false, enableSuggestions: false, autocorrect: false, obscureText: secret, maxLines: lines,
      enabled: !busy, decoration: InputDecoration(labelText:label),
    ));

  Widget action(String label, Future<String> Function() callback) =>
    FilledButton(onPressed:busy ? null : () => perform(callback), child:Text(label));

  Widget section(String title, List<Widget> children) => Card(
    color: PhoenixTheme.surface,
    surfaceTintColor: Colors.transparent,
    elevation: 0,
    shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(20), side: const BorderSide(color: PhoenixTheme.outline, width: 0.6)),
    child: Padding(padding: const EdgeInsets.all(16), child: Column(
      crossAxisAlignment: CrossAxisAlignment.stretch, children:[
        Text(title, style:Theme.of(context).textTheme.titleLarge),
        const SizedBox(height:16), ...children,
      ])));

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(
      title: const Text('فونیکس | Phoenix'),
      actions: [IconButton(tooltip: 'درباره / About', icon: const Icon(Icons.info_outline),
        onPressed: () => showDialog<void>(context: context, builder: (_) => const BuildIdentity()))],
      bottom: const PreferredSize(
        preferredSize: Size.fromHeight(3),
        child: SizedBox(height: 3, width: double.infinity,
          child: DecoratedBox(decoration: BoxDecoration(gradient: PhoenixTheme.brandGradient))),
      ),
    ),
    body: Center(child: ConstrainedBox(constraints:const BoxConstraints(maxWidth:720),
      child: SingleChildScrollView(padding:const EdgeInsets.all(16),
        child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children:[
        const Text('شروع آفلاین • آلفای خصوصی', semanticsLabel: 'شروع آفلاین، آلفای خصوصی'),
        const Text('محاسبه، راهنما و خزانه بدون حساب، اینترنت یا مدل کار می‌کنند.'),
        Text(status, key:const Key('status'), style:Theme.of(context).textTheme.titleMedium),
        if (busy) const LinearProgressIndicator(),
        OutlinedButton(onPressed: () => Navigator.of(context).push(MaterialPageRoute<void>(builder: (_) => const OfflinePage())),
          child: const Text("پرسش آفلاین / Offline")),
        Padding(
          padding: const EdgeInsets.symmetric(vertical: 12),
          child: FilledButton.icon(
            icon: const Icon(Icons.schedule),
            label: const Text('محاسبه زمان آفلاین'),
            onPressed: () => Navigator.of(context).push(MaterialPageRoute<void>(
              builder: (_) => const TimePage(),
            )),
          ),
        ),
        OutlinedButton.icon(icon: const Icon(Icons.help_outline), label: const Text('راهنمای محلی'),
          onPressed: () => Navigator.of(context).push(MaterialPageRoute<void>(builder: (_) => const GuidePage()))),
        OutlinedButton(onPressed: () => Navigator.of(context).push(MaterialPageRoute<void>(builder: (_) => const UnitPage())),
          child: const Text('تبدیل واحد / Units')),
        section('خزانه شخصی رمزنگاری‌شده', [
          const Text('عبارت عبور را جدا نگه دارید. بدون آن بازیابی ممکن نیست.'),
          const Text('با خروج از تمرکز برنامه، عبارت و متن حتی اگر ذخیره نشده باشند پاک می‌شوند. ابتدا ذخیره کنید.'),
          OutlinedButton(onPressed: lockVault, child: const Text('قفل خزانه')),
          field(phrase,'عبارت عبور مستقل خزانه',secret:true), field(note,'یادداشت محلی',lines:3),
          Wrap(spacing:8,runSpacing:8,children:[
            action('ذخیره محلی',saveNote),action('خواندن محلی',loadNote),
            if (Platform.isWindows || Platform.isAndroid || widget.pickBackup != null) ...[
              action('ذخیره بکاپ آفلاین', () => portable(false)),
              if (Platform.isAndroid || widget.pickBackup != null) ...[
                action('بازیابی از فایل', selectBackup),
                if (selected != null)
                  action('ادامهٔ بازیابی', () => portable(true)),
              ] else
                action('بازیابی از فایل', () => portable(true)),
            ],
          ]),
        ]),
        if (Platform.isWindows || Platform.isAndroid) ...[
          const Text('مدل عصبی آزمایشی است و پاسخ قابل اعتماد نیست. بستهٔ شخصی لازم است و وزنی همراه برنامه نیست.'),
          OutlinedButton(onPressed: () => Navigator.of(context).push(
          MaterialPageRoute<void>(builder: (_) => const MiniPage())), child: const Text('آزمایش Mini محلی')),
        ],
        ExpansionTile(
          title: const Text('حساب کاربری'),
          subtitle: const Text('اختیاری و آنلاین • ورود، بکاپ سرور و اشتراک'),
          children: [
            const Text('باز کردن این بخش چیزی ارسال نمی‌کند. درخواست‌های آنلاین به سرور انتخابی شما می‌روند.'),
            section('اتصال به سرور مورد اعتماد', [
              OutlinedButton(onPressed:busy ? null : verifiedSignup,
                  child:const Text('ثبت‌نام با تأیید ایمیل / Verify email')),
              field(endpoint,'آدرس HTTPS سرور'), field(email,'ایمیل'), field(password,'رمز حساب',secret:true),
              Wrap(spacing:8,runSpacing:8,children:[
                action('ورود', () => signIn(false)), action('ثبت‌نام قدیمی بدون تأیید ایمیل', () => signIn(true)),
                action('وضعیت اشتراک', () async {
                  final a = await connected.account();
                  return a['is_subscribed'] == true ? 'اشتراک فعال است.' : 'اشتراک فعال نیست.';
                }),
                action('ارسال بکاپ به سرور',uploadBackup),
                action('بازیابی از سرور',restoreBackup),
                action('خروج', () async {api?.signOut();api=null;claim=null;return 'خروج انجام شد.';}),
              ]),
            ]),
            section('تأیید پرداخت توکن', [
              field(tx,'هش تراکنش موجود'),
              DropdownButton<String>(value:plan, onChanged:busy ? null : (v) => setState(() {plan=v!;claim=null;}),
                items:const [DropdownMenuItem(value:'monthly',child:Text('ماهانه')),DropdownMenuItem(value:'yearly',child:Text('سالانه'))]),
              action('دریافت پیام امضا',requestClaim),
              if (claim != null) ...[
                SelectableText(claim!), TextButton(onPressed:busy?null:() => Clipboard.setData(ClipboardData(text:claim!)),child:const Text('کپی پیام')),
                field(signature,'امضای کیف پول (بدون کلید خصوصی)'),action('تأیید ادعای پرداخت',verifyClaim),
              ],
              const Text('این برنامه تراکنش نمی‌سازد و کلید خصوصی دریافت نمی‌کند.'),
            ]),
          ],
        ),
      ])))),
  );
}
