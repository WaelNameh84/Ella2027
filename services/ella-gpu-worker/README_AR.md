# Ella GPU Worker — خدمة توليد الفيديو

> **غير مستخدمة في مسار الفيديو الحالي.** لا تنشر هذه الخدمة ولا تضبط `LOCAL_VIDEO_WORKER_URL` لمشروع Ella. المسار المعتمد الوحيد هو عامل Wan2.2 داخل Kaggle: راجع `docs/LOCAL_VIDEO_WORKER.md` و`training/ella_wan22_kaggle_worker.py`.


هذه خدمة فعلية تربط Ella بخادم ComfyUI عبر API، وتدعم فحص الصحة والقدرات، اختيار النموذج المعلن، المهام غير المتزامنة، وتقسيم المشهد الطويل إلى مقاطع ثم دمجها بـ FFmpeg.

## مهم قبل التشغيل

- هذا المجلد لا يحتوي أوزان Wan أو ComfyUI ولا يمنح GPU مجانياً. يجب تشغيله على جهاز/خادم فيه NVIDIA GPU وComfyUI ونموذج فيديو مثبت.
- يجب تصدير Workflow من ComfyUI بصيغة **API format** وحفظه باسم `workflows/video_api.json`.
- عدّل `.env` ليتوافق مع أرقام العقد وأسماء المدخلات في Workflow الفعلي. القيم في `.env.example` أمثلة وليست ضماناً أنها تطابق أي Workflow جاهز.
- يجب أن يحتوي الـ workflow على عقدة إخراج فيديو تكتب ملفاً في ComfyUI history (مثل VHS_VideoCombine أو عقدة فيديو مكافئة). ضع رقمها في `COMFYUI_VIDEO_OUTPUT_NODE`.
- تقسيم المشهد يكرر صورة المرجع نفسها لكل مقطع ويضيف تعليمات استمرارية؛ هذا لا يضمن تطابق الوجه بنسبة 100%. للحصول على ثبات أقوى، استخدم workflow يدعم Character LoRA/Reference أو image conditioning.

## تشغيل

1. شغّل ComfyUI على المنفذ 8188 مع API متاح.
2. انسخ `.env.example` إلى `.env` وعدّل كل القيم.
3. ضع API workflow في `workflows/video_api.json`.
4. شغّل:

```bash
docker build -t ella-gpu-worker .
docker run --gpus all --env-file .env -p 8000:8000 -v "$PWD/workflows:/app/workflows" ella-gpu-worker
```

إذا كان ComfyUI في حاوية منفصلة، استخدم اسم الخدمة في `COMFYUI_URL` واجعل الحاويتين على Docker network واحدة. لا تستخدم `127.0.0.1` من داخل حاوية العامل للوصول إلى حاوية ComfyUI أخرى.

## ربط Ella

على خادم API الخاص بـ Ella:

- `LOCAL_VIDEO_WORKER_URL=https://عنوان-العامل`
- في إعدادات Video أضف مزود `Ella Local GPU Worker` ومفتاح API نفسه الموجود في `WORKER_API_TOKEN`.
- فعّل المزود ثم نفّذ Test.

## استمرارية المهام والملفات

- تحفظ سجلات المهام في SQLite داخل `ELLA_DATA_DIR` (الافتراضي `/data`).
- تحفظ ملفات MP4 النهائية في `ELLA_DATA_DIR/outputs`، ولا يُخزّن Base64 الضخم داخل SQLite.
- اربط `/data` بقرص دائم. من دون volume دائم ستضيع قاعدة البيانات والملفات عند إعادة إنشاء الحاوية.
- عند إعادة تشغيل العامل، تتحول المهام التي كانت queued/running إلى `interrupted` مع رسالة واضحة؛ لا يدّعي العامل أنه استأنف تنفيذ ComfyUI من منتصف التوليد. أعد إرسال المشهد المتأثر فقط من Ella.
- أضيف `GET /v1/jobs` لاستعراض سجل المهام.
- هذه النسخة تدعم عاملاً واحداً على مجلد بيانات واحد؛ لا تشغّل عدة replicas تشترك في SQLite/مجلد الإخراج.
- يتم نقل MP4 إلى Ella بصيغة base64 وفق عقدها الحالي، لذلك حد الملف الافتراضي 250MB.
- قيمة النموذج في `/capabilities` اسم تكوين `ELLA_MODEL_ID`؛ تأكد أن الـ workflow المحفوظ يشغّل ذلك النموذج فعلاً.


## تحقق GPU والنموذج قبل الإعلان عن الجاهزية

العامل لا يعتبر توفر GPU أو النموذج أمراً مفترضاً:
- يجب أن ينجح `nvidia-smi` ويعيد VRAM متاحة؛ عدم معرفة VRAM يعني أن النموذج غير جاهز.
- يجب وجود ملف workflow الحقيقي وتحديد عقدة إخراج الفيديو.
- يجب ضبط `ELLA_MODEL_INSTALLED=true` يدوياً بعد التأكد من وجود الأوزان الصحيحة وإمكانية تحميلها في ComfyUI.
- `/capabilities` يعرض `workflow_configured` و`installed` و`ready` كلّاً على حدة.
- `/health` لا يعرض العامل متاحاً إلا إذا كان ComfyUI متصلاً وتم اكتشاف GPU فعلياً.
