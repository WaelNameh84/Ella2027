# تدقيق توافق Finetrainers مع T4

## تصحيح تقني مهم

راجعت كود Finetrainers عند المرجع الثابت `v0.2.0` (commit `358b616f504359458df2c56e4696959c22e00926`). مسار `layerwise_upcasting` لا يعني تنفيذ ضرب المصفوفات باستخدام أنوية FP8 الأصلية: يخزّن أوزان المحوّل بصيغة FP8 ثم ينفّذ الحساب بدقة `transformer_dtype`، والافتراضي BF16. كما أن إعدادات LTX نفسها تجعل `text_encoder_dtype` و`transformer_dtype` و`vae_dtype` كلها BF16 افتراضياً. على T4 يجب ضبط الأنواع الثلاثة إلى FP16، مع `--layerwise_upcasting_modules transformer`، ثم اختبار المسار فعلياً.

الكود المثبّت يستدعي `diffusers.hooks.apply_layerwise_casting` على المحوّل قبل إضافة LoRA، ثم يضيف محولات LoRA القابلة للتدريب. لذلك أضفنا في Ella اختباراً صغيراً يستدعي نفس hook، ويستخدم FP16 للحساب مع adapter قابل للتدريب. نجاحه لا يثبت أن محوّل LTX الكامل أو text encoder أو VAE أو optimizer أو preprocessing سيعمل ضمن ذاكرة T4.

## حدود الأدلة

- رقم 5GB المنشور مشروط بتدريب فقط، دون validation، بدقة 49×512×768، rank 128، precomputation وFP8 weights وgradient checkpointing.
- التوثيق upstream يقول إن precomputation قد يتطلب ذاكرة إضافية، وقد يصل عادةً إلى أقل من 16GB؛ وهذا قريب جداً من ذاكرة T4.
- بيئة Finetrainers الموثقة جرى اختبارها على A100 مع Python 3.10.14 وPyTorch 2.5.1+cu124، وليست نفس بيئة Kaggle السابقة لدينا (Python 3.13 / PyTorch 2.11 / CUDA 13).
- لذلك لا تنزيل أوزان ولا تدريب قبل اجتياز hook smoke test على T4، ثم اختبار transformer كامل صغير، ثم اختبار خطوة optimizer وقياس VRAM. لا ترفع قفل التدريب بعد اجتياز الاختبار الصغير وحده.

## أوامر الفحص

```bash
python training/ella_t4_precision_probe.py --output /kaggle/working/ella_t4_precision_probe.json
python training/ella_model_candidate_gate.py --hardware-report /kaggle/working/ella_trainer_preflight.json
```

النتيجة المقبولة من الاختبار الصغير تسمح فقط بالانتقال إلى اختبار محوّل LTX الكامل، ولا تمنح موافقة تنزيل أو تدريب.
