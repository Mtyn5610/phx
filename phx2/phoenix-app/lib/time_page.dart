import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'time_skill.dart';

class TimePage extends StatefulWidget {
  const TimePage({super.key});

  @override
  State<TimePage> createState() => _TimePageState();
}

class _TimePageState extends State<TimePage> {
  final input = TextEditingController();
  TimeMode mode = TimeMode.work;
  TimeResult? result;

  static const errors = {
    'input_too_large': 'ورودی از ۴۰۹۶ بایت بیشتر است.',
    'empty_input': 'ابتدا زمان را وارد کنید.',
    'row_count': 'حداکثر ۳۲ سطر وارد کنید.',
    'invalid_row': 'ساعت و دقیقه را مانند ۸:۰۵ بنویسید.',
    'invalid_shift': 'پایان باید بعد از شروع و حداکثر نیمه‌شب همان روز باشد.',
    'overlap_or_order': 'بازه‌ها هم‌پوشانی دارند یا به ترتیب زمانی نیستند.',
    'mixed_formats': 'مدت و بازه را در یک فهرست ترکیب نکنید.',
    'over_24_hours': 'کارکرد روزانه از ۲۴ ساعت بیشتر است.',
    'invalid_duration': 'تا ۳۲ مدت با علامت + وارد کنید. سقف ورودی ۵۱۲ بایت است.',
  };

  @override
  void dispose() {
    input.dispose();
    super.dispose();
  }

  void calculate() {
    FocusScope.of(context).unfocus();
    setState(() => result = calculateTime(input.text, mode));
  }

  void reset(TimeMode next) {
    input.clear();
    setState(() {
      mode = next;
      result = null;
    });
  }

  Widget output(TimeResult value) {
    final row = value['row'];
    final prefix = row == null ? '' : 'سطر $row — ';
    final colors = Theme.of(context).colorScheme;
    return Semantics(
      liveRegion: true,
      child: Padding(
        padding: const EdgeInsets.symmetric(vertical: 12),
        child: value['answer'] == null
            ? Text('$prefix${errors[value['error']]}', style: TextStyle(color: colors.error))
            : Column(children: [
                const Text('مجموع ساعت و دقیقه'),
                Text(value['answer'] as String, textDirection: TextDirection.ltr,
                  style: Theme.of(context).textTheme.displaySmall?.copyWith(color: colors.primary)),
              ]),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final work = mode == TimeMode.work;
    final example = work ? '08:30-12:00\n13:00-17:15' : '1:45 + 2:30';
    return Directionality(
      textDirection: TextDirection.rtl,
      child: CallbackShortcuts(
        bindings: {
          const SingleActivator(LogicalKeyboardKey.enter, control: true): calculate,
        },
        child: Scaffold(
          appBar: AppBar(title: const Text('محاسبه زمان')),
          body: SafeArea(
            child: Align(
              alignment: Alignment.topCenter,
              child: ConstrainedBox(
                constraints: const BoxConstraints(maxWidth: 600),
                child: ListView(padding: const EdgeInsets.all(18), children: [
                  Text('محاسبه قطعی', style: Theme.of(context).textTheme.titleLarge),
                  const Text('روی همین دستگاه، بدون ارسال به سرور یا استفاده از مدل'),
                  const SizedBox(height: 16),
                  Wrap(spacing: 12, children: [
                    ChoiceChip(label: const Text('کارکرد روزانه'), selected: work,
                      onSelected: (yes) { if (yes) reset(TimeMode.work); }),
                    ChoiceChip(label: const Text('جمع مدت‌ها'), selected: !work,
                      onSelected: (yes) { if (yes) reset(TimeMode.sum); }),
                  ]),
                  const SizedBox(height: 12),
                  Text(work
                      ? 'در هر سطر یک بازه یا در هر سطر یک مدت بنویسید. حداکثر ۳۲ سطر در یک روز.'
                      : 'مدت‌ها را با + جدا کنید. مجموع می‌تواند بیشتر از ۲۴ ساعت باشد.'),
                  const SizedBox(height: 12),
                  TextField(
                    controller: input,
                    minLines: work ? 3 : 1,
                    maxLines: work ? 6 : 3,
                    keyboardType: TextInputType.multiline,
                    textDirection: TextDirection.ltr,
                    autocorrect: false,
                    enableSuggestions: false,
                    enableIMEPersonalizedLearning: false,
                    onChanged: (_) => setState(() => result = null),
                    decoration: InputDecoration(hintText: example, labelText: 'ساعت و دقیقه'),
                  ),
                  const SizedBox(height: 12),
                  Wrap(spacing: 10, runSpacing: 6, children: [
                    FilledButton(onPressed: calculate, child: const Text('محاسبه')),
                    if (input.text.isEmpty)
                      TextButton(onPressed: () => setState(() {
                        input.text = example;
                        result = null;
                      }), child: const Text('درج نمونه')),
                    TextButton(onPressed: () => reset(mode), child: const Text('پاک کردن')),
                  ]),
                  if (result != null) output(result!),
                ]),
              ),
            ),
          ),
        ),
      ),
    );
  }
}
