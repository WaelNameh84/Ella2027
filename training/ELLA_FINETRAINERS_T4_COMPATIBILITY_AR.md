# تدقيق توافق Finetrainers مع T4

## تصحيح تقني مهم

مسار `layerwise_upcasting` في Finetrainers لا يعني تنفيذ ضرب المصفوفات باستخدام أنوية FP8 الأصلية. يصف المشروع تخزين أوزان المحوّل بصيغة FP8 ثم تنفيذ الحساب بدقة `transformer_dtype`، وقيمتها الافتراضية BF16. على T4 يجب اختبار إعداد FP16 صراحةً، لأن دعم BF16/FP8 الأصلي غير متوفر على هذه البطاقة.

الكود في Finetrainers يستدعي `diffusers.hooks.apply_layerwise_casting` قبل إضافة LoRA، ثم يضيف محولات LoRA القابلة للتدريب. لذلك أضفنا في Ella اختباراً صغيراً يستدعي نفس hook، ويستخدم FP16 للحساب مع adapter قابل للتدريب. نجاحه لا يثبت أن محوّل LTX الكامل أو optimizer أو preprocessing سيعمل ضمن ذاكرة T4.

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
