import 'dart:convert';

enum TimeMode { work, sum }

/// Same wire result as the standalone Python client. No device or network I/O.
typedef TimeResult = Map<String, Object?>;

TimeResult _fail(String code, [int? row]) => {
  'source': 'unavailable', 'answer': null, 'error': code,
  if (row != null) 'row': row,
};

String _format(int minutes) =>
    '${minutes ~/ 60}:${(minutes % 60).toString().padLeft(2, '0')}';

const _clock = r'([0-9]{1,2}):([0-5][0-9])';
final _elapsed = RegExp('^ *$_clock *\$');
final _shift = RegExp('^ *$_clock *(?:-|تا|[Tt][Oo]) *$_clock *\$');
final _term = RegExp(r'^ *([0-9]{1,3}):([0-5][0-9]) *$');

int _minutes(RegExpMatch match, int first) =>
    int.parse(match[first]!) * 60 + int.parse(match[first + 1]!);

TimeResult calculateTime(String input, TimeMode mode) {
  if (input.length > 4096) return _fail('input_too_large');
  final bytes = utf8.encode(input).length;
  if (bytes > 4096) return _fail('input_too_large');
  var text = input.replaceFirst(RegExp(r'^\uFEFF'), '').replaceAll('\r\n', '\n');
  if (text.endsWith('\n')) text = text.substring(0, text.length - 1);
  if (text.isEmpty) return _fail('empty_input');
  text = _digits(text);

  var minutes = 0;
  if (mode == TimeMode.sum) {
    final terms = text.split('+');
    if (bytes > 512 || terms.length > 32) return _fail('invalid_duration');
    for (final term in terms) {
      final match = _term.firstMatch(term);
      if (match == null) return _fail('invalid_duration');
      minutes += _minutes(match, 1);
    }
    return {'source': 'deterministic', 'skill': 'duration', 'answer': _format(minutes)};
  }

  final lines = text.split('\n');
  if (lines.length > 32) return _fail('row_count');
  int? previousEnd;
  for (var i = 0; i < lines.length; i++) {
    final shift = _shift.firstMatch(lines[i]);
    if (shift != null) {
      final start = _minutes(shift, 1);
      final end = _minutes(shift, 3);
      if (start >= end || end > 1440) return _fail('invalid_shift', i + 1);
      if (previousEnd != null && start < previousEnd) {
        return _fail('overlap_or_order', i + 1);
      }
      if (i > 0 && previousEnd == null) return _fail('mixed_formats', i + 1);
      minutes += end - start;
      previousEnd = end;
    } else {
      final elapsed = _elapsed.firstMatch(lines[i]);
      if (elapsed == null) return _fail('invalid_row', i + 1);
      if (previousEnd != null) return _fail('mixed_formats', i + 1);
      minutes += _minutes(elapsed, 1);
    }
    if (minutes > 1440) return _fail('over_24_hours', i + 1);
  }
  return {'source': 'deterministic', 'skill': 'workday',
    'rows': lines.length, 'answer': _format(minutes)};
}

String _digits(String text) => text.replaceAllMapped(RegExp('[۰-۹٠-٩]'), (m) {
    final code = m[0]!.codeUnitAt(0);
    return (code - (code >= 0x6f0 ? 0x6f0 : 0x660)).toString();
  });

bool startsWithShift(String input) => _shift.hasMatch(_digits(input.split('\n').first));
