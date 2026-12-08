# Ella2027 — Wan2.2 Kaggle T4 Worker

هذا هو مسار توليد الفيديو الوحيد المعتمد في Ella2027. التنفيذ يتم داخل جلسة Kaggle بواسطة Wan2.2 TI2V-5B Turbo GGUF مع Turbo LoRA، ثم تُرفع النتيجة إلى Cloudinary.

## الملفات الفعلية

- `wael2028_v23.py`: خلية Kaggle الواحدة؛ تتحقق من بيئة GPU والأوزان وLoRA، تنفذ smoke tests، ثم تشغّل عامل Wan2.2 المستمر.
- `training/ella_wan22_kaggle_worker.py`: حلقة العامل التي تتصل بـ Ella وتستلم المهام وتنفذ ComfyUI وترفع MP4.
- `artifacts/api-server/src/routes/kaggleWorker.ts`: عقد الاتصال والـ leases وحفظ النتيجة.
- `artifacts/api-server/src/lib/sceneVideoQueue.ts`: يضع المهام في `kaggle_waiting` ويحدد العامل `kaggle-wan22`.

## الإعدادات

على Render:

- `KAGGLE_LTX_WORKER_TOKEN`: نفس السر الموجود في Kaggle Secrets. الاسم قديم للمحافظة على السر الحالي؛ يستخدم حصرياً لمصادقة عامل Wan2.2.
- `CLOUDINARY_CLOUD_NAME`
- `CLOUDINARY_API_KEY`
- `CLOUDINARY_API_SECRET`

في Kaggle Secrets، احتفظ بالسر نفسه تحت `KAGGLE_LTX_WORKER_TOKEN`. لا تنشئ مفتاحاً ثانياً ولا تضع السر داخل الخلية.

في إعدادات مزودات Ella، أضف مزود الفيديو `local-video-worker`، والصق السر نفسه كمفتاح، ثم نفّذ Test. فحص المفتاح يطابقه مع سر Render وإعدادات Cloudinary؛ لا يعني أن جلسة Kaggle متصلة الآن.

## عقد العامل

جميع الطلبات إلى `/api/kaggle-worker` تستخدم:

- `Authorization: Bearer <KAGGLE_LTX_WORKER_TOKEN>`
- `X-Ella-Worker-Engine: wan22`

المسارات:

- `GET /health`: يتحقق من المصادقة وإعداد Cloudinary.
- `POST /claim`: يستلم فقط المهام التي تحمل `worker=kaggle-wan22).
- `POST /:jobId/heartbeat`: يجدد مهلة المهمة.
- `POST /:jobId/complete`: يقبل رابط Cloudinary الموقع الخاص بالمهمة فقط.
- `POST /:jobId/fail`: يسجل فشل المهمة.

## مواصفات التوليد

- النموذج: `wan2.2-ti2v-5b` — Turbo GGUF Q4_K_M.
- LoRA: `Wan22_TI2V_5B_Turbo_lora_rank_64_fp16.safetensors`.
- ComfyUI graph يستخدم `WanImageToVideo` و`LoraLoaderModelOnly).
- صورة المرجع الخاصة بالمشهد تُرسل من API إلى Kaggle كـ data URL بعد قراءتها والتحقق منها على الخادم.
- المشاهد الطويلة تُقسم إلى مقاطع ضمن حدود ذاكرة T4، ثم تُدمج وتُفحص بـ ffprobe.
- العامل يرفع MP4 إلى Cloudinary باستخدام توقيع مؤقت أنشأه API؛ لا تُرسل مفاتيح Cloudinary السرية إلى Kaggle.

## حدود التحقق

نجاح فحص مفتاح المزود لا يثبت أن Kaggle يعمل. الجاهزية التشغيلية لا تثبت إلا عندما تظهر رسالة `ELLA_WAN22_WORKER_READY` في مخرجات Kaggle، ثم يستلم العامل مهمة فعلية ويكملها وتظهر نتيجة MP4 في المشهد داخل Ella.

هذا المسار لا يستخدم `LOCAL_VIDEO_WORKER_URL` ولا خدمة `services/ella-gpu-worker` العامة. لا تشغّل مزود LTX أو AnimateDiff القديم بالتوازي مع هذا العامل.
