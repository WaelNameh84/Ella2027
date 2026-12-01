# Ella training data preparation and model evaluation

هذه الأدوات تستخدم Python القياسي فقط. لا تنزّل نماذج، ولا تدرب أوزاناً،
ولا ترفع وسائط، ولا تتصل بـ Render أو Cloudinary.

## إنشاء سجل بيانات الفيديو

```bash
python training/ella_dataset_manifest.py --input-dir /path/to/videos --output ella_training_manifest.jsonl
```

كل ملف يبدأ بحالة مراجعة بشرية وبـ `permission_for_training=false`.
لا يُسمح بالتدريب قبل إثبات المصدر والترخيص والإذن.

## تقييم مرشحي نماذج الفيديو

اقرأ أولاً `docs/ELLA_MODEL_DECISION_MATRIX_AR.md`.
أداة التقييم لا تشغل النماذج ولا تمنح موافقة تلقائية؛ إنها تمنع ترتيب أي مرشح
إذا لم تثبت بوابات الترخيص ومصدر الأوزان وملاءمة العتاد وصحة الفيديو واكتمال benchmark.

مثال بنية ملف JSON:

```json
[
  {
    "name": "exact-checkpoint-and-revision",
    "license_verified": false,
    "weights_provenance_verified": false,
    "hardware_fit_verified": false,
    "video_artifact_valid": false,
    "benchmark_complete": false,
    "scores": {}
  }
]
```

بعد تنفيذ الاختبارات، تُملأ البوابات والدرجات من القياسات الفعلية فقط.
كل درجة من 0 إلى 5. لا تضع درجة تخمينية ولا تعتبر عدم الاختبار صفراً للجودة؛
المرشح غير المكتمل يبقى NOT_RANKABLE.

```bash
python training/ella_model_scorecard.py candidates.json --output results.json
```

لا تعتبر نتيجة الأداة وحدها اعتماداً إنتاجياً؛ يلزم تدقيق بشري واختبارات تكامل.

## تدقيق ملفات الفيديو قبل تجهيز الحزم
شغّل تدقيق الوسائط قبل تقسيم البيانات؛ يتحقق من وجود video stream وصحة المدة والأبعاد وFPS، ويحسب SHA-256 ويكشف الملفات المتطابقة:
```bash
python training/ella_media_audit.py --manifest ella_training_manifest.jsonl --output ella_media_audit.json
```
إذا غاب ffprobe أو كان الملف غير صالح أو مكرراً، يفشل التدقيق ولا ينبغي إدخال ذلك الصف في التدريب. دفتر Kaggle يشغّل هذا التدقيق قبل إنشاء حزم character/motion/cinematic. هذه الأداة لا تصلح الملفات ولا ترفعها ولا تغيّرها.


## بوابة جاهزية بيانات التدريب
بعد إنشاء حزم character/motion/cinematic، شغّل:
```bash
python training/ella_training_preflight.py --pack-dir ella_training_pack --media-audit ella_media_audit.json --output ella_training_preflight.json
```
تتحقق البوابة من اكتمال train/validation/test، والحد الأدنى للمجموعات التسلسلية المستقلة، وعدم تسرب المجموعة نفسها بين الأقسام، وموافقة التدريب والمراجعة البشرية، ونجاح تدقيق ملفات الوسائط. الحدود الافتراضية 10 مجموعات تدريب و3 تحقق و3 اختبار؛ يمكن تعديلها عبر معاملات CLI عند الحاجة. هذه بوابة جودة بيانات وليست تصريحاً بتدريب الأوزان.

اقرأ أيضاً `training/ELLA_DATASET_BLUEPRINT_AR.md` و`training/ELLA_FIRST_RUN_RUNBOOK_AR.md` قبل أول جلسة GPU.


## LTX metadata export (no media copies)
After a profile passes `ella_training_preflight.py`, export LTX-Video-Trainer metadata with `training/ella_ltx_metadata_export.py`. It requires an explicit `caption_en` field, emits train/validation/test JSON metadata, and does not copy videos or start preprocessing/training. See `training/ELLA_LTX_METADATA_EXPORT_AR.md`.

## فحص عمليات الدقة على T4 دون تنزيل أوزان

بعد فحص موارد الجلسة، يمكن تشغيل `training/ella_t4_precision_probe.py`:
```bash
python training/ella_t4_precision_probe.py --output ella_t4_precision_probe.json
```
يختبر FP16 matmul/backward، ثم تخزين/استرجاع FP8 يتبعه حساب FP16/backward. هذا لا يختبر native FP8 matmul ولا يثبت أن Fake FP8 في إصدار finetrainers المحدد يعمل مع LTX. لا تفتح بوابة تنزيل الأوزان أو التدريب بناءً على هذه النتيجة وحدها؛ يجب اختبار كود التنفيذ الفعلي والإصدار المثبت، ثم اختبار forward/backward لوحدة LTX كاملة مع قياس الذاكرة.
