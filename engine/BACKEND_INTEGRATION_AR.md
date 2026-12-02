# عقد توصيل مزود الفيديو — Ella

قبل وصل أي checkpoint أو API، يجب تعريف قدراته الفعلية في `BackendCapabilities`. لا تُستنتج ميزات مثل الصوت الأصلي أو Lip Sync أو Reference Conditioning من اسم النموذج أو من وصف تسويقي.

## ترتيب التوصيل
1. تعريف القدرات المدعومة فعلياً من وثائق المزود واختباراته.
2. إنشاء `RenderRequirements` من إعدادات طلب المستخدم.
3. تشغيل `check_compatibility` قبل تنزيل الأوزان أو حجز GPU.
4. رفض الطلب أو تحويله إلى مسار متعدد المراحل إذا كانت هناك ميزة غير مدعومة.
5. التحقق من ملف الفيديو الناتج عبر ffprobe، ثم حفظ metadata وقياسات زمن التنفيذ.

## قواعد مهمة
- `supports_character_reference` لا تعني وحدها ضمان ثبات الهوية؛ يجب أن يحدد Backend طريقة conditioning ويختبرها.
- `supports_native_audio` منفصلة عن إخراج TTS خارجي.
- `supports_lip_sync` لا تُفعّل إلا إذا كان المزود يخرج مزامنة شفاه فعلية.
- الحدود الصفرية في max_width/max_height/max_duration تعني أن الحد غير محدد، لا أن القدرة غير محدودة مثبتة.
- لا تعتمد أي مواصفة أداء قبل benchmark على GPU المستهدف.

## اختبار دون GPU
```bash
PYTHONPATH=engine python -m unittest discover -s engine/tests -v
```


## Backend تجريبي محلي — CogVideoX-2B
أضيف backends/cogvideox2b_local.py كمسار فحص inference، وليس اعتماداً للمحرك النهائي.

- لا ينزّل الأوزان مطلقاً؛ يجب توفير مجلد Diffusers محلي كامل يحتوي model_index.json، ويستخدم local_files_only=True.
- يتطلب CUDA وDiffusers وAccelerate، ويستخدم FP16 وCPU offload وVAE slicing/tiling.
- يقبل english_prompt صريحاً من Story Director؛ لا يترجم العربية تلقائياً ولا يدّعي فهمها.
- يعلن T2V فقط، 720×480، 8 FPS، حتى 6 ثوانٍ، ولا يدعم الصوت الأصلي أو Lip Sync أو صور مراجع الشخصيات.
- لا يُعد مناسباً لتدريب LoRA على T4؛ متطلبات التدريب الرسمية أعلى بكثير من ذاكرة T4. هذا backend مخصص لاختبار الاستدلال المحلي إذا توفر checkpoint مسبقاً.
- لا توصل هذا المرشح إلى Render أو العامل الحالي قبل اختبار فيديو فعلي، وفحصه بـ ffprobe، وقياس زمنه وVRAM/RAM وتقييم جودته.

مثال بعد توفر checkpoint محلياً فقط:
```python
from backends.cogvideox2b_local import CogVideoX2BLocalBackend
backend = CogVideoX2BLocalBackend("/path/to/local/CogVideoX-2b")
backend.load()
```
لا تشغّل load() على Kaggle قبل مراجعة تقرير الموارد وحجم جميع ملفات checkpoint. لا يوجد تنزيل أو inference في اختبارات CPU.


## فرض التوافق قبل التوليد

إذا أعلن backend عن `capabilities`، فإن `render_project` يطلب `RenderRequirements` صريحة قبل إنشاء أي مهمة. تتحقق البوابة من أن FPS يطابق FPS القصة، وأن المدة المطلوبة لا تقل عن أطول لقطة، ثم تفحص الدقة والمدة والصوت والميزات التي أعلنها backend. Backends الاختبارية القديمة التي لا تعلن capabilities تستمر عبر مسار الاختبار البسيط؛ أما أي backend فعلي فيجب أن يعلن قدراته ويُمرّر له عقد المتطلبات.
