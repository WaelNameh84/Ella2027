# قياس الأداء وقبول الجودة — Ella Cinematic Engine

## Benchmark
يسجل `ella_benchmark.py` نتائج التنفيذ الفعلية بصيغة JSONL: اسم المزود وإصدار النموذج والعتاد والدقة وFPS والمدة المطلوبة والمنفذة وزمن التنفيذ وذروة VRAM وبصمة ملف الفيديو. لا يسجل ملفاً غير صالح. يجب ملء القيم من backend وقياس العتاد الحقيقي؛ لا تستخدم قيماً تقديرية على أنها قياسات.

## مراجعة الجودة البشرية
يسجل `ella_quality_eval.py` ستة محاور من 1 إلى 5:
- fidelity بصري
- طبيعية الحركة
- ثبات الشخصيات
- الكاميرا والتكوين
- الاستقرار الزمني
- الحوار ومزامنة الشفاه

لا يُقبل النموذج إلا بعد العدد المطلوب من العينات ومراجعتها، مع عدم وجود عيوب وعدم انخفاض أي محور عن الحد. التقييم لا يحاول استنتاج الجودة آلياً من النص أو اسم النموذج.

## أوامر الاختبار
```bash
PYTHONPATH=engine python -m unittest discover -s engine/tests -v
```

## مقارنة عادلة بين أكثر من Backend
أضيفت أداتا:
- `ella_benchmark_runner.py`: تشغّل مجموعة حالات JSON ثابتة على checkpoint محلي فقط، تقيس زمن التنفيذ وذروة VRAM، وتتحقق من stream الفيديو عبر ffprobe قبل التسجيل. لا تنزّل الأوزان ولا تستبدل الملفات الموجودة.
- `ella_benchmark_report.py`: تلخص القياسات وتقارن median realtime factor وVRAM. تمنع إصدار ترتيب ما لم يوجد نموذجان على الأقل وثلاث حالات مشتركة افتراضياً، دون تكرار للحالات، ومع revision مثبت لكل نموذج.

مثال إعداد الحالات:
```json
[
  {"case_id":"walk","seed":202701,"duration_seconds":2,
   "english_prompt":"A person walks naturally through a sunlit room, stable camera."},
  {"case_id":"closeup","seed":202702,"duration_seconds":2,
   "english_prompt":"A cinematic close-up with subtle natural head movement."},
  {"case_id":"environment","seed":202703,"duration_seconds":2,
   "english_prompt":"A slow cinematic dolly through a detailed old library."}
]
```

تشغيل المرشح التجريبي المحلي فقط:
```bash
python engine/ella_benchmark_runner.py --model-dir /local/checkpoint --model-revision EXACT_REVISION --cases cases.json --output-dir benchmark_outputs --ledger benchmark.jsonl
python engine/ella_benchmark_report.py benchmark.jsonl
```

يجب تشغيل الحالات نفسها بالإعدادات نفسها لكل Backend قبل المقارنة. لا تستخدم revision مثل `latest` أو `local-unpinned` للحصول على ترتيب. CogVideoX adapter الحالي هو الوحيد المربوط بهذا runner الآن، ولا يعني ذلك اعتماده أو أنه النموذج النهائي.
