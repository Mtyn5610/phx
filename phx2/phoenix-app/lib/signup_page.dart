import 'dart:async';
import 'package:flutter/material.dart';
import 'phoenix_api.dart';

class SignupPage extends StatefulWidget {
  final String server, email;
  final ApiTransport? transport;
  final DateTime Function()? clock;
  const SignupPage({super.key, required this.server, required this.email, this.transport, this.clock});
  @override
  State<SignupPage> createState() => _SignupPageState();
}

class _SignupPageState extends State<SignupPage> {
  late final server = TextEditingController(text:widget.server);
  late final email = TextEditingController(text:widget.email);
  final code = TextEditingController(), password = TextEditingController();
  PhoenixApi? pending;
  Timer? ticker;
  DateTime? expiry, retry, blocked;
  DateTime get now => widget.clock?.call() ?? DateTime.now();
  String message = '';
  bool busy = false, sent = false, english = false;

  String tr(String fa, String en) => english ? en : fa;
  int seconds(DateTime? deadline) => deadline == null ? 0 :
      (deadline.difference(now).inMilliseconds / 1000).ceil().clamp(0, 600).toInt();

  @override
  void dispose() {
    ticker?.cancel();
    pending?.signOut();
    for (final c in [server,email,code,password]) {
      c.dispose();
    }
    super.dispose();
  }

  void tick() {
    if (!mounted) return;
    if (sent && seconds(expiry)==0) {
      code.clear();
      password.clear();
      sent = false;
      message = tr('کد منقضی شد. دوباره درخواست دهید.', 'Expired. Request a new code.');
    }
    if (!sent && seconds(retry)==0) ticker?.cancel();
    setState(() {});
  }

  Future<void> submit(bool finish) async {
    if (busy || seconds(blocked)>0 || (!finish && seconds(retry)>0) || (finish && (!sent || seconds(expiry)==0))) return;
    FocusScope.of(context).unfocus();
    setState(() { busy=true; message=''; });
    try {
      final address = email.text.trim();
      if (!RegExp(r'^[^@\s<>]+@[^@\s<>]+$').hasMatch(address)) throw const FormatException();
      final api = pending ??= PhoenixApi(server.text, transport:widget.transport);
      if (finish) {
        final request = api.finishSignup(address,code.text.trim(),password.text);
        code.clear();
        password.clear();
        await request;
        if (!mounted || ModalRoute.of(context)?.isCurrent != true) {
          api.signOut();
          return;
        }
        sent = false;
        retry = null;
        pending = null;
        Navigator.pop(context, api);
        return;
      }
      code.clear();
      password.clear();
      await api.beginSignup(address);
      if (!mounted) return;
      sent=true;
      expiry=now.add(const Duration(minutes:10));
      retry=now.add(const Duration(minutes:1));
      message=tr('درخواست پذیرفته شد. آخرین کد را وارد کنید.', 'Request accepted. Enter the latest code.');
    } on ApiException catch (e) {
      if (e.status==429) {
        retry=now.add(const Duration(minutes:1));
        blocked=retry;
        message=tr('تلاش زیاد. یک دقیقه صبر کنید.', 'Too many attempts. Wait one minute.');
      } else if (e.status==503 || e.status==404) {
        message=tr('تأیید ایمیل در دسترس نیست.', 'Email verification unavailable.');
      } else {
        message=tr('ثبت‌نام انجام نشد. اطلاعات یا اعتبار کد را بررسی کنید.',
            'Registration failed. Check your details and code validity.');
      }
    } on FormatException {
      message=tr('نشانی، اطلاعات یا پاسخ سرور معتبر نیست.', 'Invalid address, details or server response.');
    } catch (_) {
      message=tr('نتیجه نامشخص است. اتصال را بررسی کنید.', 'Outcome unknown. Check your connection.');
    } finally {
      if (mounted) {
        if (!sent) pending=null;
        ticker?.cancel();
        if (sent || seconds(retry)>0) ticker=Timer.periodic(const Duration(seconds:1),(_)=>tick());
        setState(() => busy=false);
      }
    }
  }

  Widget field(TextEditingController controller, String label, {bool secret=false}) =>
      Padding(padding:const EdgeInsets.symmetric(vertical:8),child:TextField(
        controller:controller, enabled:!busy && (secret || !sent), obscureText:secret,
        autocorrect:false,enableSuggestions:false,enableIMEPersonalizedLearning:false,
        textDirection:TextDirection.ltr, decoration:InputDecoration(labelText:label)));

  @override
  Widget build(BuildContext context) {
    final wait=seconds(retry);
    return Directionality(textDirection:english ? TextDirection.ltr : TextDirection.rtl,
      child:Scaffold(appBar:AppBar(title:Text(tr('تأیید ایمیل','Verify email')),actions:[
        TextButton(onPressed:busy ? null : ()=>setState(() {english=!english; message='';}),
          child:Text(tr('English','فارسی')))]),
      body:SafeArea(child:ListView(padding:const EdgeInsets.all(16),children:[
        Text(tr('فقط برای سرور مورد اعتماد با تأیید ایمیل فعال. کد را به کسی ندهید.',
          'Only use a trusted server with verification enabled. Never share the code.')),
        field(server,tr('سرور HTTPS','HTTPS server')),
        field(email,tr('ایمیل','Email')),
        if (sent) ...[
          Text(tr('اعتبار تقریبی به ثانیه: ${seconds(expiry)}','Approximate seconds left: ${seconds(expiry)}')),
          field(code,tr('کد ۴۳ نویسه‌ای','43-character code'),secret:true),
          field(password,tr('رمز جدید، ۸ تا ۱۲۸ نویسه','New password, 8–128 characters'),secret:true),
          FilledButton(onPressed:busy || seconds(blocked)>0 ? null : ()=>submit(true),
              child:Text(tr('تأیید و ساخت حساب','Verify and create account'))),
        ],
        if (busy) const LinearProgressIndicator(),
        Semantics(liveRegion:true,child:Text(message)),
        OutlinedButton(onPressed:busy || wait>0 ? null : ()=>submit(false),
          child:Text(wait>0 ? tr('ارسال دوباره در $wait ثانیه','Resend in $wait seconds') :
            sent ? tr('ارسال دوباره','Resend') : tr('درخواست کد','Request code'))),
        TextButton(onPressed:()=>Navigator.pop(context),child:Text(tr('لغو','Cancel'))),
      ]))));
  }
}
