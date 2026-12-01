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
