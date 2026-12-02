# تصدير بيانات Finetrainers — Ella

هذا التصدير منفصل عن `ella_ltx_metadata_export.py`. ملف LTX metadata السابق مخصص لصيغة LTX-Video-Trainer، ولا يجب اعتباره تلقائياً dataset config لمدرب Finetrainers.

لـ Finetrainers المثبّت عند `358b616f504359458df2c56e4696959c22e00926`، يدعم تحميل الفيديو محلياً بصيغة `VideoFileCaptionFileListDataset`: ملف `prompts.txt` وملف `videos.txt` بنفس ترتيب الأسطر. الأداة الجديدة تنشئ هذه الصيغة لكل split، وتصدر `dataset_config.json` يستخدم train فقط. تبقى validation وtest خارج إعداد التدريب.

```bash
python training/ella_finetrainers_dataset_export.py \
  --pack-dir /kaggle/working/ella_training_pack \
  --preflight /kaggle/working/ella_training_preflight.json \
  --profile motion \
  --output-dir /kaggle/working/ella_finetrainers \
  --frames 49 --height 512 --width 768
```

لا تنسخ الأداة ملفات الفيديو ولا تنزّل أوزاناً ولا تبدأ التدريب. تشترط `caption_en` وموافقة التدريب والمراجعة البشرية، وتتحقق من بوابة البيانات. إعداد 49×512×768 هو bucket بحثي منشور وليس إثباتاً أن التدريب سيلائم T4.
