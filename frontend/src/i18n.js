// Lightweight English/Urdu UI dictionary.
//
// Strings are keyed by their English source text so that a missing entry
// always falls back to readable English instead of a blank label or a key.
// Language is chosen per session from the school's default language, and the
// user's explicit toggle is persisted in localStorage.

const URDU = {
  // Navigation and shell
  'Overview': 'جائزہ',
  'Students': 'طلبہ',
  'Academics': 'تعلیمی ڈھانچہ',
  'Guardians': 'سرپرست',
  'Teachers': 'اساتذہ',
  'Users': 'صارفین',
  'Audit Log': 'آڈٹ لاگ',
  'Delegations': 'اختیارات',
  'Roles': 'کردار',
  'Attendance': 'حاضری',
  'Meetings': 'ملاقاتیں',
  'Timeline': 'ٹائم لائن',
  'AI Reports': 'اے آئی رپورٹس',
  'Homework': 'ہوم ورک',
  'Exams': 'امتحانات',
  'Announcements': 'اعلانات',
  'Complaints': 'شکایات',
  'Suggestions': 'تجاویز',
  'Feedback': 'رائے',
  'Finance': 'مالیات',
  'Chatboard': 'چیٹ بورڈ',
  'Settings': 'ترتیبات',
  'Unified School': 'یونیفائیڈ اسکول',
  'Management platform': 'انتظامی پلیٹ فارم',
  'School workspace': 'اسکول ورک اسپیس',
  'WORKSPACE': 'ورک اسپیس',
  'PREFERENCES': 'ترجیحات',
  'School assistant': 'اسکول اسسٹنٹ',
  'Get insights and help with daily school operations.':
    'روزمرہ اسکولی کارروائیوں میں مدد اور بصیرت حاصل کریں۔',
  'Open assistant': 'اسسٹنٹ کھولیں',
  'Sign out': 'سائن آؤٹ',
  'Sign in': 'سائن ان',
  'Workspace': 'ورک اسپیس',
  'Notifications': 'اطلاعات',
  'Notifications ({count} unread)': 'اطلاعات ({count} غیر پڑھی)',
  'Mark all read': 'سب پڑھی گئی نشان زد کریں',
  'Loading…': 'لوڈ ہو رہا ہے…',
  'Loading.': 'لوڈ ہو رہا ہے۔',
  'No notifications.': 'کوئی اطلاع نہیں۔',
  'Switch language to Urdu': 'زبان اردو میں تبدیل کریں',
  'Switch language to English': 'زبان انگریزی میں تبدیل کریں',
  'Skip to main content': 'مرکزی مواد پر جائیں',
  'Primary navigation': 'بنیادی نیویگیشن',
  'Workspace header': 'ورک اسپیس ہیڈر',
  'Preview mode': 'پیش نظارہ موڈ',
  'School Admin': 'اسکول ایڈمن',

  // Overview
  'THURSDAY, SCHOOL WORKSPACE': 'جمعرات، اسکول ورک اسپیس',
  'Good day, {name}': 'خوش آمدید، {name}',
  'there': 'آپ',
  'Here’s what’s happening across your school today.':
    'آج آپ کے اسکول میں کیا ہو رہا ہے۔',
  'Quick action': 'فوری کارروائی',
  'New conversation': 'نئی گفتگو',
  'Total students': 'کل طلبہ',
  'Registered learners': 'رجسٹرڈ طلبہ',
  'Staff directory': 'عملے کی فہرست',
  'Attendance today': 'آج کی حاضری',
  'Daily attendance': 'روزانہ حاضری',
  'Fee collection': 'فیس وصولی',
  'Finance overview': 'مالی جائزہ',
  'Recent students': 'حالیہ طلبہ',
  'Latest student records in your workspace':
    'آپ کے ورک اسپیس میں تازہ ترین طلبہ ریکارڈ',
  'View all': 'سب دیکھیں',
  'Active': 'فعال',
  'Unassigned': 'غیر مختص',
  'No student records yet': 'ابھی کوئی طالب علم ریکارڈ نہیں',
  'Connect your account and add students through the API.':
    'اپنا اکاؤنٹ منسلک کریں اور API کے ذریعے طلبہ شامل کریں۔',
  'School Assistant': 'اسکول اسسٹنٹ',
  'Your AI-powered school workspace is ready for future automation.':
    'آپ کا اے آئی سے چلنے والا اسکول ورک اسپیس مستقبل کی خودکاری کے لیے تیار ہے۔',
  'Explore chatboard': 'چیٹ بورڈ دیکھیں',
  'Role-based dashboard': 'کردار کے مطابق ڈیش بورڈ',
  'Sign in to see live numbers for your role, school and classes.':
    'اپنے کردار، اسکول اور کلاسز کے لیے براہِ راست اعداد دیکھنے کے لیے سائن ان کریں۔',
  'Loading dashboard…': 'ڈیش بورڈ لوڈ ہو رہا ہے…',
  'Try again': 'دوبارہ کوشش کریں',
  'Updated from live school data': 'اسکول کے براہِ راست ڈیٹا سے اپ ڈیٹ',
  'Nothing here yet.': 'ابھی یہاں کچھ نہیں۔',
  'Fees collected': 'وصول شدہ فیس',
  'Outstanding fees': 'واجب الادا فیس',
  'Open complaints': 'زیرِ التوا شکایات',
  'Unread notifications': 'غیر پڑھی اطلاعات',
  'My classes': 'میری کلاسز',
  'Pending corrections': 'زیرِ التوا تصحیحات',
  'My children': 'میرے بچے',
  'Homework due': 'واجب الادا ہوم ورک',
  'Upcoming exams': 'آنے والے امتحانات',
  'Total invoices': 'کل انوائسز',
  'Overdue invoices': 'میعاد گزری انوائسز',
  'Available slots': 'دستیاب سلاٹس',
  'Upcoming meetings': 'آنے والی ملاقاتیں',
  'Latest announcements': 'تازہ ترین اعلانات',
  'Active student records': 'فعال طالب علم ریکارڈز',
  'Active teacher accounts': 'فعال اساتذہ اکاؤنٹس',
  'Attendance marked today': 'آج کی نشان زد حاضری',
  'Collected against invoiced fees': 'انوائس شدہ فیس کے مقابلے میں وصولی',
  'Unpaid and partial invoices': 'غیر ادا شدہ اور جزوی انوائسز',
  'Complaints awaiting resolution': 'حل کے منتظر شکایات',
  'Notifications waiting for you': 'آپ کے منتظر اطلاعات',
  'Classes assigned to you': 'آپ کو تفویض کردہ کلاسز',
  'Homework assigned in your classes': 'آپ کی کلاسز میں دیا گیا ہوم ورک',
  'Attendance corrections awaiting review': 'جائزے کے منتظر حاضری تصحیحات',
  'Verified linked children': 'تصدیق شدہ منسلک بچے',
  'Homework still to submit': 'ابھی جمع کرنے والا ہوم ورک',
  'Scheduled exams for your class': 'آپ کی کلاس کے شیڈول شدہ امتحانات',
  'Active invoices in the school': 'اسکول میں فعال انوائسز',
  'Invoices past their due date': 'میعاد گزری انوائسز',
  'Open meeting slots': 'دستیاب ملاقات سلاٹس',
  '{marked} of {expected} marked': '{expected} میں سے {marked} نشان زد',
  'No attendance marked today': 'آج کوئی حاضری نشان زد نہیں',
  '{amount} invoiced': '{amount} کی انوائس',
  '{count} unpaid invoices': '{count} غیر ادا شدہ انوائسز',
  'No outstanding invoices': 'کوئی واجب الادا انوائس نہیں',
  'Your email is not verified yet. Verify it to secure password recovery.':
    'آپ کا ای میل ابھی تصدیق شدہ نہیں۔ پاس ورڈ بازیابی محفوظ بنانے کے لیے اس کی تصدیق کریں۔',
  'Verify email': 'ای میل کی تصدیق کریں',

  // Students
  'Student records for your school': 'آپ کے اسکول کے طلبہ ریکارڈ',
  '{count} records': '{count} ریکارڈز',
  'No students loaded. Sign in with an initialized school account.':
    'کوئی طالب علم لوڈ نہیں ہوا۔ initialized اسکول اکاؤنٹ سے سائن ان کریں۔',

  // Common labels
  'Status': 'حالت',
  'Actions': 'کارروائیاں',
  'Name': 'نام',
  'Email': 'ای میل',
  'Password': 'پاس ورڈ',
  'Role': 'کردار',
  'Date': 'تاریخ',
  'Amount': 'رقم',
  'Save': 'محفوظ کریں',
  'Cancel': 'منسوخ کریں',
  'Delete': 'حذف کریں',
  'Edit': 'ترمیم',
  'Add': 'شامل کریں',
  'Remove': 'ہٹائیں',
  'Search': 'تلاش',
  'Close': 'بند کریں',
  'Publish': 'شائع کریں',
  'Archive': 'محفوظ شدہ',
  'Back to sign in': 'سائن ان پر واپس',

  // Settings
  'Sign in to view school settings.': 'اسکول کی ترتیبات دیکھنے کے لیے سائن ان کریں۔',
  'Timezone': 'ٹائم زون',
  'Default language': 'پہلے سے طے شدہ زبان',
  'English': 'انگریزی',
  'Urdu': 'اردو',
  'Complaint SLA': 'شکایت SLA',
  'Complaint SLA (hours)': 'شکایت SLA (گھنٹے)',
  'Future attendance': 'مستقبل کی حاضری',
  'Allowed': 'اجازت ہے',
  'Blocked': 'مسدود',
  'These rules are managed by school administrators.':
    'یہ قواعد اسکول کے منتظمین سنبھالتے ہیں۔',
  'You can see the policy but not change it.':
    'آپ پالیسی دیکھ سکتے ہیں مگر تبدیل نہیں کر سکتے۔',
  'Allow future-dated attendance': 'مستقبل کی تاریخ کی حاضری کی اجازت دیں',
  'Allow complaint rejection': 'شکایت مسترد کرنے کی اجازت دیں',
  'Saving…': 'محفوظ ہو رہا ہے…',
  'Save settings': 'ترتیبات محفوظ کریں',
  'School settings saved.': 'اسکول کی ترتیبات محفوظ ہو گئیں۔',
  'How these rules are enforced': 'یہ قواعد کیسے نافذ ہوتے ہیں',
  'The API blocks future attendance unless allowed, marks complaints overdue after the SLA window, and removes the rejected complaint option when rejection is disabled. The default language is applied on sign-in; timezone is used for attendance-day calculations.':
    'API مستقبل کی حاضری کو اجازت کے بغیر روکتا ہے، SLA مدت کے بعد شکایات کو زائد المیعاد قرار دیتا ہے، اور مسترد کرنے کی اجازت بند ہونے پر شکایت مسترد کرنے کا اختیار ہٹا دیتا ہے۔ پہلے سے طے شدہ زبان سائن ان پر لاگو ہوتی ہے؛ ٹائم زون حاضری کے دن کے حساب کے لیے استعمال ہوتا ہے۔',

  // Announcements
  'Sign in to view announcements.': 'اعلانات دیکھنے کے لیے سائن ان کریں۔',
  'Title': 'عنوان',
  'Audience': 'سامعین',
  'School-wide': 'پورے اسکول کے لیے',
  'Class': 'کلاس',
  'No classes': 'کوئی کلاس نہیں',
  'Priority': 'ترجیح',
  'Normal': 'عام',
  'Urgent': 'فوری',
  'Expires on': 'اختتام کی تاریخ',
  'Message': 'پیغام',
  'Publish immediately': 'فوراً شائع کریں',
  'Publish announcement': 'اعلان شائع کریں',
  'Save draft': 'ڈرافٹ محفوظ کریں',
  'External delivery': 'بیرونی ترسیل',
  'Disabled (in-app only). Configure a provider to enable email, SMS, WhatsApp or push delivery.':
    'غیر فعال (صرف ایپ کے اندر)۔ ای میل، SMS، واٹس ایپ یا پش ترسیل کے لیے پرووائیڈر ترتیب دیں۔',
  'Send pending deliveries': 'زیر التواء ترسیل بھیجیں',
  'Sending…': 'بھیجا جا رہا ہے…',
  'New': 'نیا',
  'until {date}': 'تک {date}',
  'Mark read': 'پڑھا ہوا نشان زد کریں',
  'No announcements yet.': 'ابھی کوئی اعلان نہیں۔',

  // Chatboard
  'School conversations': 'اسکول کی گفتگو',
  'Members': 'اراکین',
  '{count} active': '{count} فعال',
  'Add a school member…': 'اسکول کا رکن شامل کریں…',
  'creator': 'بانی',
  'conversation': 'گفتگو',
  'No conversations yet. Start one with New conversation.':
    'ابھی کوئی گفتگو نہیں۔ نئی گفتگو سے شروع کریں۔',
  'Sign in to create a conversation.': 'گفتگو بنانے کے لیے سائن ان کریں۔',
  'Select a conversation': 'گفتگو منتخب کریں',
  'Or create a new school conversation.': 'یا نئی اسکول گفتگو بنائیں۔',
  'Start the conversation.': 'گفتگو شروع کریں۔',
  'Write a message...': 'پیغام لکھیں...',
  'Send message': 'پیغام بھیجیں',
  'Live': 'لائیو',
  'Polling': 'پولنگ',
  'School workspace conversation': 'اسکول ورک اسپیس گفتگو',

  // Authentication
  'Welcome back': 'خوش آمدید',
  'Sign in to your school workspace.': 'اپنے اسکول ورک اسپیس میں سائن ان کریں۔',
  'Forgot password?': 'پاس ورڈ بھول گئے؟',
  'First-time setup: register an administrator using the backend API documentation.':
    'پہلی بار ترتیب: بیک اینڈ API دستاویزات کے ذریعے منتظم رجسٹر کریں۔',
  'Reset password': 'پاس ورڈ ری سیٹ کریں',
  'Enter your account email and we will send a reset code.':
    'اپنے اکاؤنٹ کا ای میل درج کریں، ہم ری سیٹ کوڈ بھیجیں گے۔',
  'Send reset code': 'ری سیٹ کوڈ بھیجیں',
  'Sending…': 'بھیجا جا رہا ہے…',
  'Choose a new password': 'نیا پاس ورڈ منتخب کریں',
  'Paste the reset code and set a new password.':
    'ری سیٹ کوڈ پیسٹ کریں اور نیا پاس ورڈ مقرر کریں۔',
  'Reset code': 'ری سیٹ کوڈ',
  'New password': 'نیا پاس ورڈ',
  'Update password': 'پاس ورڈ اپ ڈیٹ کریں',
  'Updating…': 'اپ ڈیٹ ہو رہا ہے…',
  'Resend code': 'کوڈ دوبارہ بھیجیں',
  'Verify your email': 'اپنا ای میل تصدیق کریں',
  'Send a verification code, then paste it below.':
    'تصدیقی کوڈ بھیجیں، پھر نیچے پیسٹ کریں۔',
  'Send verification code': 'تصدیقی کوڈ بھیجیں',
  'Verification code': 'تصدیقی کوڈ',
  'Verifying…': 'تصدیق ہو رہی ہے…',
  'Close sign in dialog': 'سائن ان ڈائیلاگ بند کریں',
  'Proposal created. Nothing runs until a reviewer approves it.':
    'تجویز تیار ہو گئی۔ جائزہ لینے والا منظور کرنے تک کچھ نہیں چلے گا۔',
  'Approve and execute "{action}"?': '"{action}" منظور کر کے چلائیں؟',
  'Action executed.': 'کارروائی مکمل ہو گئی۔',
  'Why are you rejecting this proposal?': 'آپ یہ تجویز کیوں مسترد کر رہے ہیں؟',
  'Proposal rejected.': 'تجویز مسترد کر دی گئی۔',
  'Sign in to use the assistant.': 'اسسٹنٹ استعمال کرنے کے لیے سائن ان کریں۔',
  'Assistant': 'اسسٹنٹ',
  'Turn an instruction into an approval-gated action. Nothing runs until a reviewer approves it.':
    'ہدایت کو منظوری سے مشروط کارروائی میں بدلیں۔ جائزہ لینے والا منظور کرنے تک کچھ نہیں چلے گا۔',
  'Refresh': 'تازہ کریں',
  'AI provider': 'اے آئی فراہم کنندہ',
  'disabled': 'غیر فعال',
  'Pending approval': 'منظوری کا انتظار',
  'Executed': 'مکمل',
  'Rejected': 'مسترد',
  'AI provider is disabled. You can still prepare a structured action; it needs the same human approval.':
    'اے آئی فراہم کنندہ غیر فعال ہے۔ آپ پھر بھی منظم کارروائی تیار کر سکتے ہیں؛ اسے بھی انسانی منظوری درکار ہوگی۔',
  'Action': 'کارروائی',
  'e.g. Parent meeting': 'مثلاً والدین کا اجلاس',
  'Body': 'متن',
  'What should the announcement say?': 'اعلان میں کیا لکھا ہو؟',
  'Complaint tracking code': 'شکایت کا ٹریکنگ کوڈ',
  'Assignee email': 'تفویض شدہ شخص کا ای میل',
  'Note': 'نوٹ',
  'Optional instructions for the assignee': 'تفویض شدہ شخص کے لیے اختیاری ہدایات',
  'Starts at': 'شروع وقت',
  'Ends at': 'اختتام وقت',
  'Preparing…': 'تیار ہو رہا ہے…',
  'Prepare proposal': 'تجویز تیار کریں',
  'Ask the assistant': 'اسسٹنٹ سے پوچھیں',
  'e.g. announcement: Sports day | Sports day starts at 9am | urgent':
    'مثلاً announcement: Sports day | Sports day starts at 9am | urgent',
  'Ask assistant': 'اسسٹنٹ سے پوچھیں',
  'Proposals': 'تجاویز',
  'Every proposal needs an eligible reviewer before anything executes.':
    'ہر تجویز کو کچھ چلانے سے پہلے اہل جائزہ لینے والا درکار ہے۔',
  'Instruction': 'ہدایت',
  'Complaint': 'شکایت',
  'Safety flags': 'حفاظتی اشعار',
  'Result': 'نتیجہ',
  'Error': 'خرابی',
  'Requested by {name}': '{name} نے درخواست کی',
  'unknown': 'نامعلوم',
  'Reviewed by {name}': '{name} نے جائزہ لیا',
  'Approve': 'منظور کریں',
  'Reject': 'مسترد کریں',
  'No assistant proposals yet.': 'ابھی کوئی اسسٹنٹ تجویز نہیں۔',
  'Announcement draft': 'اعلان کا مسودہ',
  'Assign complaint': 'شکایت تفویض کریں',
  'Meeting slot': 'ملاقات کا سلاٹ',
  'pending_approval': 'منظوری کا انتظار',
  'executed': 'مکمل',
  'rejected': 'مسترد',
  'failed': 'ناکام',
  'Failed': 'ناکام',
};

export const LANGUAGES = ['EN', 'UR'];

export function translate(lang, text, vars) {
  const value = lang === 'UR' ? (URDU[text] ?? text) : text;
  if (!vars) return value;
  return value.replace(/\{(\w+)\}/g, (match, key) =>
    Object.prototype.hasOwnProperty.call(vars, key) ? String(vars[key]) : match
  );
}

export function localeOf(lang) {
  return lang === 'UR' ? 'ur-PK' : 'en-PK';
}

export function dirOf(lang) {
  return lang === 'UR' ? 'rtl' : 'ltr';
}

export const STORAGE_KEY = 'us_lang';
