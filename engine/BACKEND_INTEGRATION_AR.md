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
