"""Original paired field notes, composed offline. No source documents ingested."""
import hashlib
import json
import random
import re
from collections import Counter

# Setting, observation, explanation, practical check. Parallel authored scenes.
SCENES = """
greenhouse|قطره‌های آب روی شیشه نشستند|هوای مرطوب کنار سطح سرد خنک شد|دمای شیشه را با هوای گلخانه مقایسه کن|drops formed on the glass|damp air cooled against a cold surface|compare the glass temperature with the air
گلخانه
lighthouse|نور پشت مه کم‌رنگ شد|قطره‌های ریز نور را پراکنده کردند|از همان نقطه در هوای صاف نگاه کن|the beam faded in fog|tiny droplets scattered light|look from the same spot on a clear night
فانوس دریایی
pottery studio|کاسه پس از خشک شدن کوچک شد|خروج آب ذرات رس را به هم نزدیک کرد|پیش از خشک شدن دور کاسه را روی کاغذ بکش|the bowl shrank as it dried|losing water brought clay particles closer|trace the rim before drying
کارگاه سفال
library|صدای قدم در سالن خالی پیچید|سطوح سخت صدا را بازتاب دادند|صدای قدم را پیش و پس از پهن کردن فرش ضبط کن|footsteps echoed in the empty hall|hard surfaces reflected sound|record footsteps before and after laying a rug
کتابخانه
orchard|شاخه زیر بار میوه خم شد|وزن میوه به شاخه فشار آورد|شکل شاخه را بعد از برداشت ثبت کن|a branch bent under its fruit|the fruit weighed down the branch|sketch the branch after harvest
باغ میوه
bakery|خمیر در کاسه بالا آمد|مخمر گاز تولید کرد و حباب‌ها در خمیر ماندند|سطح آغازین خمیر را روی کاسه علامت بزن|dough rose in the bowl|yeast produced gas trapped in bubbles|mark the initial level on the bowl
نانوایی
print shop|جوهر روی کاغذ نازک پخش شد|مایع میان تارهای کاغذ حرکت کرد|روی دو جنس کاغذ یک قطره جوهر بگذار|ink spread over thin paper|liquid travelled between fibres|place a drop of ink on each paper type
چاپخانه
harbour|طناب خیس سنگین‌تر شد|آب میان رشته‌های طناب ماند|طناب را پیش و پس از خشک شدن وزن کن|wet rope felt heavier|water stayed between the strands|weigh the rope before and after drying
بندر
music room|صدای سیم کوتاه‌تر زیرتر بود|با کشش یکسان سیم کوتاه‌تر تندتر لرزید|فقط طول بخش آزاد سیم را تغییر بده|the shorter string sounded higher|at equal tension the shorter string vibrated faster|vary only the free length of the string
اتاق موسیقی
darkroom|سایه با نزدیک شدن عروسک به چراغ بزرگ شد|عروسک بخش بزرگ‌تری از مخروط نور را پوشاند|جای پرده را ثابت نگه دار و عروسک را جابه‌جا کن|the shadow grew near the lamp|the puppet blocked a wider cone of light|keep the screen fixed and move the puppet
تاریکخانه
kitchen|نمک در آب گرم زودتر حل شد|گرما حرکت ذرات را تندتر کرد|اندازهٔ دانه‌ها و میزان هم زدن را یکسان بگیر|salt dissolved sooner in warm water|heat sped up particle motion|match grain size and stirring
آشپزخانه
courtyard|سایهٔ دیوار عصر دراز شد|ارتفاع ظاهری خورشید کم شد|انتهای سایه را در چند نوبت با گچ مشخص کن|the wall cast a longer evening shadow|the sun appeared lower in the sky|mark the tip of the shadow with chalk throughout the afternoon
حیاط
sewing room|بخیه‌ها کج شدند|پارچه زیر پایه لغزید|پیش از دوخت اصلی روی تکه‌ای اضافه تمرین کن|the seam wandered|fabric slipped under the foot|try a spare scrap before sewing the garment
خیاطی
planetarium|ستاره‌های کم‌نور ناپدید شدند|نور زمینه تضاد تصویر را کم کرد|روشنایی زمینه را آرام تغییر بده|faint stars disappeared|background lighting reduced contrast|change the ambient light gradually
آسمان‌نما
garden shed|جوانه به سوی پنجره خم شد|رشد دو سوی ساقه در نور جانبی متفاوت بود|هر روز از زاویهٔ ثابت عکس بگیر|a shoot bent towards the window|side lighting led to uneven stem growth|take a daily photograph from a fixed angle
اتاق باغبانی
boat workshop|قایق کاغذی فرو رفت|آب وارد بدنه شد و وزن بالا رفت|بدنه را برای پیدا کردن شکاف نگاه کن|the paper boat sank|water entered the hull and added weight|inspect the hull for gaps
کارگاه قایق
weaving hall|نقش پارچه فشرده شد|فاصلهٔ ردیف‌ها کمتر شد|تعداد ردیف‌ها را در طول یکسان بشمار|the pattern grew denser|rows moved closer together|count rows across equal lengths
سالن بافندگی
river bend|شن پشت تخته‌سنگ جمع شد|جریان کندتر توان حمل شن کمتری داشت|از ساحل جای رسوب را روی نقشه بکش|sand gathered behind a rock|slower water carried less sand|map the deposit from the bank
پیچ رودخانه
art classroom|رنگ آبی روشن‌تر شد|افزودن سفید بازتاب نور را بیشتر کرد|نمونه‌های رنگ را زیر یک چراغ بچین|the blue paint looked lighter|white pigment increased reflection|arrange the swatches under one lamp
کلاس نقاشی
train station|زمان اعلامی با ساعت دیواری فرق داشت|ساعت دیواری عقب مانده بود|هر دو زمان را با ساعت مرجع بسنج|the announcement disagreed with the wall clock|the wall clock was running slow|compare both times with a reference clock
ایستگاه قطار
archive|پیدا کردن نامه طول کشید|برچسب پوشه با فهرست نمی‌خواند|عنوان روی پوشه را با مدخل فهرست تطبیق بده|finding a letter took ages|the folder label differed from the index|match the folder title against the catalogue entry
بایگانی
market|ترازو با ظرف خالی عدد نشان داد|وزن ظرف از خوانش کم نشده بود|پیش از افزودن کالا ترازو را با همان ظرف صفر کن|the scale showed a reading for an empty jar|the jar mass was included|tare the scale with the same jar before adding goods
بازار
map room|دو مسیر روی کاغذ هم‌اندازه بودند|نقشه‌ها مقیاس متفاوت داشتند|فاصله‌ها را با راهنمای مقیاس به یک واحد تبدیل کن|two routes looked equally long on paper|the maps used different scales|convert both distances using their scale bars
اتاق نقشه
photo studio|تصویر دوچرخه تار شد|دوچرخه هنگام نوردهی حرکت کرد|زمان نوردهی کوتاه‌تری را امتحان کن|the bicycle looked blurred|it moved during exposure|try a shorter exposure
آتلیه
ice rink|یخ نزدیک در ورودی آب شد|هوای گرم از در باز وارد شد|دمای کنار در را با مرکز سالن بسنج|ice melted near the entrance|warm air entered through the open door|compare the temperature near the entrance with the centre
پیست یخ
observatory|تصویر ماه لرزید|باد پایهٔ دوربین را تکان داد|پایه را از مسیر باد دور کن|the moon appeared to shake|wind moved the tripod|shelter the tripod from the wind
رصدخانه
bus stop|صف مسافران طولانی شد|اتوبوس بعدی دیر رسید|زمان رسیدن را در چند روز یادداشت کن|the queue grew longer|the next bus arrived late|log arrival times over several days
ایستگاه اتوبوس
rehearsal hall|دو صدا با هم شنیده نشدند|نوازندگان در لحظه‌های متفاوت شروع کردند|آغاز هر دو اجرا را با ضرب مشترک هماهنگ کن|the notes came apart|the musicians began at different moments|use a shared beat to start both parts
سالن تمرین
bookbindery|صفحه‌ها از لبه بیرون زدند|ورق‌ها پیش از برش جابه‌جا شدند|پیش از صحافی گوشه‌ها را روی هم بگذار|pages stuck out along the edge|the sheets shifted before trimming|align the corners before binding
صحافی
tea house|چای در نعلبکی زودتر خنک شد|سطح بیشتری با هوا تماس داشت|حجم برابر چای را در ظرف‌های متفاوت بریز|tea cooled faster in a saucer|more surface was exposed to air|pour equal volumes into different dishes
چایخانه
bird hide|پرندگان از آبگیر دور شدند|صدای ناگهانی آن‌ها را ترساند|از دور و در سکوت رفتار پرنده‌ها را ثبت کن|birds left the pond|a sudden noise startled them|watch quietly from a distance
پناهگاه پرنده‌نگری
bicycle shop|چرخ آزاد زود ایستاد|لنت به طوقه ساییده شد|فاصلهٔ لنت و طوقه را بررسی کن|the spinning wheel stopped early|a brake pad rubbed the rim|inspect the gap between pad and rim
تعمیرگاه دوچرخه
community radio station|صدای گوینده ضعیف شد|فاصلهٔ او از میکروفون بیشتر شد|یک جمله را در فاصله‌های متفاوت ضبط کن|the presenter sounded faint|the speaker moved away from the microphone|record one sentence at different distances
رادیوی محلی
museum|رنگ پارچه کنار پنجره پرید|نور به رنگدانه‌ها آسیب زد|رنگ روی پارچه را با بخش پنهان آن بسنج|fabric near the window faded|light damaged the dyes|compare the exposed surface with a hidden fold
موزه
""".strip().splitlines()

# Composition uses different rhetorical roles, not numeric substitutions.
FORMS = [
    ("{n} به {s} رسید. {o}. کسی دلیل را نمی‌دانست. در راه برگشت کنار طرحش نوشت: شاید {c}.",
     "{n} arrived at the {s}. One detail stood out: {o}. On the way home a possible reason came to mind: {c}."),
    ("چرا چنین اتفاقی افتاد؟ چون {c}. در گزارش {s} می‌خوانیم که {o}. این توضیح را می‌توان آزمود.",
     "Consider the {s}. Why did that happen? Perhaps because {c}. The evidence so far is that {o}."),
    ("— {n}، در {s} چه دیدی؟\n— دیدم که {o}.\n— راه بررسی چیست؟\n— پیشنهاد من این است: {p}.",
     "“What did you see at the {s}, {n}?” “I noticed that {o}.” “How could we check?” “My advice is to {p}.”"),
    ("راهنمای کار در {s}\nابتدا بنویس چه چیزی تغییر کرد. سپس {p}. نتیجه را جدا از حدس اولیه بنویس که می‌گفت {c}.",
     "Field guide to the {s}. Describe the change first. Next, {p}. Separate the result from the original guess that {c}."),
    ("نامه‌ای از {s}\nدوست من، یادت هست گفتی {c}؟ امروز اتفاق جالبی افتاد. {o}. هنوز پرسش‌های زیادی دارم. با مهر، {n}",
     "Postcard from the {s}. Remember your idea that {c}? Something curious happened today: {o}. I still have questions. Yours, {n}"),
    ("{n} دفتر گمشده را در {s} پیدا کرد. آخرین صفحه فقط یک جمله داشت: «{p}.» برای فهمیدن منظور نویسنده به صفحهٔ قبل برگشت.",
     "{n} found a lost notebook in the {s}. The last page held a single instruction: “Please {p}.” The page before it offered a clue."),
    ("عنوان نمایشگاه: راز {s}. زیر عکس نوشته بود «{o}». {n} از بازدیدکنندگان خواست پیش از کنار زدن پرده توضیحی پیشنهاد کنند.",
     "Exhibit: mystery at the {s}. The caption read “{o}”. Before lifting the curtain, {n} invited visitors to suggest an explanation."),
    ("برای تکرار بررسی در {s}، شرایط را روی یک کارت ثبت کن. {p}. اگر نتیجه فرق کرد، یادداشت {n} را پاک نکن.",
     "To repeat the investigation at the {s}, record conditions on a card. Then {p}. If results differ, keep the original notes by {n}."),
    ("— فکر می‌کنی {c}؟\n— ممکن است. بهتر است از روی یک مشاهده تصمیم نگیریم.\n— پس {p} و فردا خبر بده.",
     "“Do you think {c}?” “Possibly. One observation is thin evidence.” “Then {p} and tell me tomorrow.”"),
    ("دو ستون بکش. در ستون مشاهده بنویس «{o}». در ستون توضیح احتمالی بنویس «{c}». جای این دو را عوض نکن.",
     "Draw two columns. Under observation write “{o}”. Under possible explanation write “{c}”. The distinction matters."),
    ("صبح در {s} همه عجله داشتند. فقط {n} ایستاد تا ببیند چرا چنین شد. روی برگهٔ بعدی با خط درشت نوشت: «{p}.»",
     "Everyone hurried through the {s} that morning. Only {n} stopped to wonder why. In large letters the next page said: “First, {p}.”"),
    ("— گزارش {s} را خلاصه کن.\n— {o}.\n— {n} چه توضیحی داد؟\n— به گمان او {c}.",
     "“Sum up the report from the {s}.” “We found that {o}.” “What did {n} suggest?” “The working theory was that {c}.”"),
]


def documents():
    for lang in ("fa", "en"):
        fa = lang == "fa"
        for j, form in enumerate(FORMS):
            for i in range(0, len(SCENES), 2):
                s, *parts = SCENES[i].split("|")
                o,c,p = parts[:3] if fa else parts[3:]
                name = ("باران آرش مینا نوید سارا امید لاله شیدا" if fa else
                        "Jay Pia Finn Iris Sam Jo Kit Ada").split()[(i//2+j)%8]
                yield lang, j, form[not fa].format(n=name, s=SCENES[i+1] if fa else s, o=o,c=c,p=p)


def key(text):
    return " ".join(re.findall(r"\w+", text.casefold()))


def audit(tok, dev):
    import prepare_mini
    from completion_dev import items
    docs = list(documents())
    normalized = {key(d) for _,_,d in docs}
    if len(normalized) != len(docs):
        raise ValueError("Repeated document")
    # One-way overlap gate only. No held-out answers or prompts logged/scored.
    text = " | ".join(sorted(normalized))
    def collision(q):
        return (" "+key(q)+" ") in (" "+text+" ")
    if (any(collision(r["turns"][0]) for r in dev)
            or any(collision(q) for _,_,q,_ in items())
            or any(collision(turns[0]) for split,_,_,turns in prepare_mini.rows()
                   if split.startswith("heldout"))):
        raise ValueError("Evaluation overlap")
    random.Random(91).shuffle(docs)
    tokens = []
    for lang in ("fa","en"):
        selected = [d for l,_,d in docs if l == lang]
        words = [key(d).split() for d in selected]
        grams = Counter(tuple(w[i:i+5]) for w in words for i in range(len(w)-4))
        print(lang, len(selected), sum(len(tok.encode(d)) for d in selected),
              len(grams), sum(grams.values()), flush=True)
    for _,_,d in docs:
        tokens.extend(tok.encode(d))
    print("source", hashlib.sha256(json.dumps(docs).encode()).hexdigest(), len(tokens))
    return tokens
