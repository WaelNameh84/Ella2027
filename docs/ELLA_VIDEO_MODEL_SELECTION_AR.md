# اختيار نموذج الفيديو للتدريب — مراجعة 1 ديسمبر 2026

## الخلاصة التنفيذية

أقرب مرشح منخفض الذاكرة يستحق الفحص هو **LTX-Video legacy 2B** عبر مسار LoRA في Hugging Face `finetrainers`، وليس LTX-2.5. لكنه ليس معتمداً على Tesla T4 حتى الآن.

المصفوفة الرسمية لـ`finetrainers` تعرض حد LoRA مقداره 5GB لـLTX-Video، لكن هذا الرقم مشروط بتدريب فقط دون validation، بدقة/عدد إطارات `49x512x768`، rank 128، precomputation، أوزان FP8 وgradient checkpointing. كما أن precomputation قد يرفع الذاكرة إلى أقل من 16GB عادةً، وهذا قريب جداً من ذاكرة T4 الاسمية (~15GB). لا يجوز نقل رقم 5GB إلى T4 على أنه ضمان تشغيل.

## مقارنة المسارات

| المسار | رقم الذاكرة المنشور | قرار T4 |
|---|---:|---|
| LTX-Video 2B + finetrainers | 5GB بشروط FP8/precompute/no validation | مرشح بحثي؛ FP8 native غير متاح على T4 CC 7.5 |
| LTX-Video 2B official trainer low-VRAM | إعداد موصى به لبطاقات 24GB | غير مناسب مباشرةً؛ T4 أقل من 24GB وإعداد المثال يستخدم BF16 وFP8-Quanto |
| CogVideoX-2B LoRA | نحو 47GB في وصف التدريب المنشور | مرفوض على T4 |
| Wan 2.2 TI2V-5B | لا يوجد رقم LoRA موثوق معتمد هنا | غير معتمد |
| LTX-2.5 22B | 32GB+ للمتطلبات المحلية | غير مناسب لـT4 |

## لماذا لا نبدأ التنزيل؟

- Tesla T4 بمعمارية Turing، compute capability 7.5، لا يملك FP8 tensor cores الأصلية ولا BF16 tensor cores الحديثة.
- إعداد LTX official low-VRAM ليس إعداد T4: يتطلب 24GB بحسب توثيق المدرب، ويستخدم BF16 وFP8-Quanto.
- مسار finetrainers ذي 5GB يتطلب التحقق من دعم/محاكاة FP8 على T4، ومن precomputation والذاكرة الحرة، ولم نجد قياس T4 منشوراً يثبت ذلك. كما أن مثال التدريب المنشور في الوسم v0.2.0 يستخدم إعداد تشغيل متعدد البطاقات (بطاقتان عبر PTD)، وليس وصفة مثبتة لبطاقة T4 واحدة.
- تدريب LoRA لا يساوي full fine-tuning. لن نعد بتدريب أوزان النموذج الأساسية كاملة على T4.

## المسار التقني المقترح للاختبار

1. تثبيت مصدر المدرب وإصداره المحدد (stable tag) بعد مراجعة متطلبات البيئة.
2. التحقق من model spec والـtarget modules وdataset schema؛ لا نخلط config من LTX trainer مع finetrainers.
3. بناء فحص precision يثبت أن المسار يعمل على T4 دون الاعتماد على native FP8/BF16.
4. precompute لمقطع/عينة واحدة فقط وقياس ذروة VRAM/RAM والقرص.
5. forward/backward تجريبي واحد مع LoRA rank صغير، ثم التأكد من finite loss وتغيّر أوزان adapter وحفظ/استئناف checkpoint.
6. لا نبدأ مجموعة تدريب أو تنزيل checkpoint كامل قبل نجاح كل البوابات أعلاه.

## فصل المدربين الثلاثة

لن ندرّب ثلاثة LoRAs مستقلة مباشرةً قبل إثبات أن واحدة تعمل. بعد إثبات مسار LTX:
- Character: هوية/وجه/شعر/ملابس عبر زوايا ومشاهد مختلفة.
- Motion: ميكانيكا الجسم، التلامس، الاتجاه، مراحل الفعل.
- Cinematic: تكوين وإضاءة وعدسة وحركة كاميرا ولون.

هذه adapters تخصصات، وليست ثلاثة نماذج أساس منفصلة. يمكن أن نبدأ بAdapter واحد يثبت جدوى التخصيص ثم نقيس إذا كان فصلها يحسن النتائج.

## مصادر تقنية تمت مراجعتها

- Hugging Face finetrainers: support matrix وشروط رقم 5GB لـLTX-Video: https://github.com/huggingface/finetrainers
- Lightricks LTX-Video Trainer: https://github.com/Lightricks/LTX-Video-Trainer
- ملف LTXV 2B low-VRAM (المثال يحدد 24GB وBF16 وFP8-Quanto): https://github.com/Lightricks/LTX-Video-Trainer/blob/main/configs/ltxv_2b_lora_low_vram.yaml
- Lightricks LTX-Video: LTX-Video 0.9.x legacy، وLTX-2.5 هو الإصدار الأحدث: https://github.com/Lightricks/LTX-Video

## الحالة

هذا قرار بحث واختبار توافق فقط. لم تُنزّل أوزان، ولم يبدأ تدريب، ولم يتم اعتماد الجودة أو السرعة.
