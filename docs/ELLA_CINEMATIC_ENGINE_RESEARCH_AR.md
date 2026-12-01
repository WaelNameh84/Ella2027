# Ella Cinematic Engine — قرارات البحث والتصميم

## خلاصة مقارنة التقنيات

| المرجع | التقنية المنشورة | ما نستفيد منه | قرار Ella |
|---|---|---|---|
| Seedance 2.5 | تخطيط متعدد الوسائط ومراجع صوت/صورة/فيديو | تنظيم القصة والمراجع وتوجيه اللقطات | نستنسخ الفكرة المعمارية فقط، لا الأوزان أو النظام المغلق |
| Wan 2.2 | MoE يفصل خبراء إزالة الضوضاء حسب مراحل timestep، وبيانات جمالية مصنفة | فصل التخطيط عن تحسين التفاصيل، ووسوم الكاميرا والإضاءة والتكوين | مرشح جودة أعلى؛ TI2V-5B بعد فحص الموارد |
| LTX-2.3 | نموذج DiT مشترك للصوت والفيديو، نسخة distilled من 8 خطوات | التقطير والتزامن الصوتي المرئي | مرجع معماري؛ 22B أكبر من هدف T4 |
| HunyuanVideo-1.5 | DiT 8.3B و3D causal VAE وSSTA ومرحلة super-resolution | ضغط زمني/مكاني، attention انتقائي، تحسين مرحلي | مستبعد قانونياً للاتحاد الأوروبي حسب نص اتفاقية الترخيص المنشور |
| CogVideoX-2B | Expert Transformer مع ضغط فيديو زمني/مكاني | خط أساس قابل للتجربة والتخصيص بترخيص Apache-2.0 | المرشح الأول لاختبار T4 |

## ملاحظة قانونية حاسمة
اتفاقية Tencent HunyuanVideo-1.5 المنشورة تنص صراحةً على أن الاتفاقية لا تسري في الاتحاد الأوروبي والمملكة المتحدة وكوريا الجنوبية. لذلك لا نستخدم هذا النموذج أو مشتقاته في مشروع Ella الموجّه من السويد. يجب مراجعة الترخيص الكامل لأي إصدار قبل تنزيله أو تدريبه أو نشره.

## بنية Ella المستهدفة

```text
Story / Prompt
    |
Director + Story Planner
    |
Character Bible + Reference Images
    |
Shot Planner (lens / framing / camera / lighting / action)
    |
Generator Adapter (CogVideoX baseline -> Wan candidate)
    |
Temporal Quality Evaluator
    |                         |
Retry / refine                Audio + Dialogue + Lip Sync
    |                         |
    +---------- Assembler ----+
                  |
          MP4 + SRT + metadata
```

## تصميم بيانات التدريب
كل سجل تدريب يجب أن يحتوي على:
- video_path أو frames_path
- caption يصف الفعل والحركة والبيئة
- camera_motion وshot_type وlighting عند توفرها
- character_id ثابت عند وجود شخصية مرجعية
- source/license/provenance
- split = train أو validation

نمنع إدخال ملفات مجهولة المصدر أو فيديوهات لا تسمح تراخيصها بالتدريب. نحتفظ بمجموعة validation ثابتة لا تدخل التدريب.

## معايير المقارنة
1. Prompt adherence: هل نفذ الفعل المطلوب؟
2. Temporal consistency: هل تتغير ملامح الوجه والملابس بلا سبب؟
3. Motion quality: هل الحركة مستمرة وطبيعية أم تقفز؟
4. Composition: هل الكادر والإضاءة والتكوين مقصودة؟
5. Artifact rate: تشوهات الوجه واليدين والخلفية.
6. Throughput: وقت التوليد لكل ثانية فيديو على نفس العتاد.
7. Reproducibility: نفس seed والإعدادات تعطي نتائج قابلة للمقارنة.

لا نعتمد على تقييم ذاتي فقط؛ نحفظ الإعدادات والفيديوهات ونتائج القياس لكل تجربة.
