# طبقة الإنتاج المستقلة — Ella Cinematic Engine

هذه الطبقة قابلة للتطوير والاختبار دون Kaggle أو GPU أو تنزيل أوزان.

## ما تنفذه الآن
- عقد موحد للقصة والشخصيات واللقطات مع تحقق من المعرّفات والحوارات والمدد.
- بناء Character Bible وقفل أوصاف الهوية والملابس عبر اللقطات.
- توسيع مواصفات كل لقطة مع تعليمات الاستمرارية وسياسة استخدام مراجع الشخصية.
- إنشاء Timeline للحوار وملف SRT. التوقيت الحالي **تقديري** حتى يعيد مزود TTS المدد الحقيقية لكل جملة.
- تجهيز مجلد مشروع موحد وملفات manifest.
- واجهة Protocol لمزود الفيديو؛ لا يتم اختيار مزود وهمي ولا ادعاء توليد عند غياب Backend.
- أدوات FFmpeg اختيارية لفحص الفيديو وتجميع اللقطات وإضافة الصوت والترجمة.

## تجهيز مشروع من ملف JSON
من مجلد المستودع:
```bash
PYTHONPATH=engine python -c "from ella_pipeline import load_story,prepare_project; s=load_story('engine/ELLA_STORY_EXAMPLE.json'); print(prepare_project(s,'/tmp/ella_project'))"
```

## اختبارات دون GPU
```bash
PYTHONPATH=engine python -m unittest discover -s engine/tests -v
```

## ما لا تدّعيه هذه الطبقة
- Prompt continuity لا يضمن تطابق الوجه؛ يلزم backend يدعم image/reference conditioning أو identity embeddings.
- الحوار لا يصبح صوتاً مسموعاً بمجرد إنشاء SRT؛ يلزم مزود TTS ومحاذاة توقيت الصوت الفعلي.
- لا يحدث توليد فيديو دون Backend حقيقي.
- أدوات FFmpeg تحتاج تثبيت ffmpeg وffprobe محلياً.

هذه الطبقة لا تتصل بـRender ولا تغيّر إعدادات Ella 2027 الحالية.


## إضافات طبقة التوصيل والتقييم
- `ella_backend_contract.py`: تعريف صريح لقدرات المزود والتحقق من توافق الطلب قبل تشغيله.
- `ella_benchmark.py`: سجل JSONL لقياسات الأداء الفعلية وبصمة الناتج.
- `ella_quality_eval.py`: بوابة مراجعة بشرية بستة محاور جودة.
- `BACKEND_INTEGRATION_AR.md` و`EVALUATION_AR.md`: تعليمات التوصيل والقبول.
- GitHub Actions workflow في `.github/workflows/ella-engine-tests.yml` لتشغيل اختبارات CPU تلقائياً عند دفع تغييرات الفرع.

## تشغيل كامل الاختبارات
```bash
PYTHONPATH=engine python -m unittest discover -s engine/tests -v
```

تتضمن الاختبارات اختبارات mock لعقد التوليد فقط؛ لا تمثل توليد فيديو حقيقياً ولا تقيس جودة نموذج.


## سجل مراجع الشخصيات وخطة الحركة
- استخدم `ReferenceRegistry` لتسجيل صور مرجعية محلية يقدمها المستخدم. يخزن النظام نسخة داخل مجلد المشروع مع SHA-256، نوع المرجع، حالة موافقة بشرية، واسم المراجع.
- لا تُدرج الصور غير المعتمدة في manifest الذي يمر إلى Backend.
- `prepare_project(..., reference_registry=registry)` يضيف المراجع المعتمدة إلى مواصفات اللقطات وملف manifest.
- `render_project(..., reference_registry=registry)` يرفض البدء إذا وُجدت مراجع معتمدة ولم يعلن Backend دعمه الصريح لـ reference conditioning.
- `MotionPlan` يفصل حركة الموضوع والكاميرا والسرعة ووضعية البداية والنهاية والقيود الزمنية.
- هذه الحقول لا تخلق دعماً غير موجود داخل النموذج؛ يجب أن يحولها adapter إلى واجهات conditioning المدعومة.

