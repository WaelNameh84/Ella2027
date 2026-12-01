# تصدير بيانات Ella إلى صيغة LTX-Video

بعد نجاح `ella_training_preflight.py`، يمكن تصدير metadata لملف LTX-Video-Trainer دون نسخ ملفات الفيديو:

```bash
python training/ella_ltx_metadata_export.py \
  --pack-dir /kaggle/working/ella_training_pack \
  --preflight /kaggle/working/ella_training_preflight.json \
  --profile character \
  --output-dir /kaggle/working/ella_ltx_character
```

ينتج `train.json` و`validation.json` و`test.json`، وكل صف فيه `caption` و`media_path` كما في دليل LTX-Video-Trainer. يجب أن يحتوي كل صف على `caption_en` صريح؛ لا توجد ترجمة آلية مخفية. لا ينسخ هذا الأمر الفيديوهات ولا ينزّل أوزاناً.

بعد ذلك، يتطلب LTX-Video-Trainer مرحلة preprocessing لتوليد video latents وtext embeddings. لا تشغّل preprocessing على T4 قبل اعتماد بوابة النموذج والذاكرة؛ هذه العملية نفسها قد تستهلك GPU والقرص. راجع ملف التصدير `export_report.json`.
