# حالة تنفيذ تدريب Ella Cinematic Engine
آخر تحديث: 2026-12-01

## المنفذ في الفرع
- تدقيق بيانات التدريب مع موافقة صريحة وترخيص ومراجعة بشرية.
- تقسيم حسب sequence/source group لمنع تسرب لقطات من المصدر نفسه بين train/validation/test.
- ثلاثة توصيفات تدريب: الشخصية، الحركة، والسينماتوغرافيا.
- دورة حياة LoRA عامة: إرفاق adapter عبر PEFT بعد تحديد وحدات الاستهداف، وحفظ adapter وحالة optimizer/scheduler وRNG، والاستئناف من LATEST.
- حلقة تدريب عامة تقبل loss function من backend النموذج.
- فحص GPU قبل التدريب، وإقفال التدريب افتراضياً.
- بوابة قبول نموذج ترفض المرشحات إذا غاب إثبات الترخيص أو مصدر الأوزان أو backend التدريب أو ملاءمة العتاد أو حقوق البيانات أو خطة التحقق.
- سجل مرجعي لـCogVideoX-2B: وثائق Diffusers الرسمية تذكر 47GB VRAM لتدريب LoRA بحجم batch=1؛ لذلك لا يمر على T4 ذي 15GB.
- اختبارات CPU/mock للتحقق من التهيئة والإقفال والحفظ والاستئناف وبوابات اختيار النموذج.

## غير المنفذ عمداً
- لم يتم تنزيل checkpoint أو قبول نموذج أساس.
- لم يتم تدريب أوزان فعلية؛ لا توجد ملفات LoRA مدربة حتى الآن.
- لم يتم تنفيذ backend خاص بـLTX أو Wan أو CogVideoX أو Vimoo.
- لم يتم إجراء benchmark على Kaggle/T4، ولا اعتماد جودة أو سرعة إنتاجية.
- لم يتم ربط المحرك بتطبيق Render أو العامل الحالي.

## شروط فتح التدريب
1. توثيق ترخيص الأوزان وحق استخدامها، وحقوق البيانات.
2. اختيار checkpoint محدد وrevision ثابت.
3. تنفيذ backend يحدد target modules ومسار conditioning/loss بدقة.
4. اجتياز فحص VRAM/RAM ومساحة القرص على جلسة Kaggle الفعلية.
5. نجاح اختبار توليد artifact صالح، ثم benchmark متكرر.
6. بعدها فقط يُسمح بتغيير allow_training إلى true وتشغيل تدريب محدود مع حفظ دوري.

## أوامر الفحص
```bash
python -m unittest discover -s training/tests -v
python training/ella_adapter_runtime.py --config training/ELLA_RUNTIME_CONFIG.example.json
python training/ella_model_gate.py --candidate cogvideox-2b --evidence evidence.json --available-vram-gib 15
```

هذه الملفات لا تعدّل إعدادات Render أو Cloudinary أو العامل الحالي أو مفاتيح الأسرار.
