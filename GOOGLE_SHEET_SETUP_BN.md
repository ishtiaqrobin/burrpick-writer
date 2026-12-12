# নিজের Google Sheet ব্যবহার করার সম্পূর্ণ গাইড (Ez Writer)

এই গাইড অনুসরণ করলে আপনি Ez Writer-এর বর্তমান Google Sheet বাদ দিয়ে **আপনার নিজের Google Sheet** দিয়ে অ্যাক্টিভেশন, কোটা ও এক্সপায়ারি সিস্টেম চালাতে পারবেন।

---

## 🔎 প্রথমে বুঝে নিন: কোডে কী কী জায়গায় Sheet ব্যবহার হচ্ছে

`ez_writer/app.py` ফাইলে মোট **৩টি জিনিস** আপনার নিয়ন্ত্রণে আছে:

| #   | কী                              | কোথায়                            | কাজ                                 |
| --- | ------------------------------- | --------------------------------- | ----------------------------------- |
| ১   | **Service Account Credentials** | `ez_writer/settings.json`         | Google Sheets API-তে লগইন করার জন্য |
| ২   | **Sheet ID (এনক্রিপ্টেড)**      | `app.py` → `_SEC_S_ID` (লাইন ~৫৭) | কোন স্প্রেডশিটে ডেটা পড়া/লেখা হবে  |
| ৩   | **Sheet-এর কলাম স্ট্রাকচার**    | `app.py` → `Sheet1!A:F`           | কোন কলামে কী তথ্য থাকবে             |

> ⚠️ **গুরুত্বপূর্ণ:** `settings.json` ফাইলে বর্তমানে যে Service Account আছে, সেটি হয়তো আপনার শিটে অ্যাক্সেস পাবে না। তাই **নিজের Service Account বানানোই সবচেয়ে নিরাপদ ও সঠিক পদ্ধতি**।

---

## ধাপ ১: একটি নতুন Google Sheet তৈরি করুন

1. ব্রাউজারে [https://sheets.new](https://sheets.new) খুলুন (অথবা Google Drive → New → Google Sheets)।
2. ফাইলের নাম দিন, যেমন: `Ez Writer License`.
3. নিচের বাম কোণে **শিটের নাম** দেখুন। ডিফল্টভাবে `Sheet1` থাকে — **এটাই রাখুন** (নাহলে কোডে `Sheet1` নাম বদলাতে হবে)।
4. এখন ব্রাউজারের অ্যাড্রেস বার থেকে **Sheet ID** কপি করুন।

   URL দেখতে এমন হবে:

   ```
   https://docs.google.com/spreadsheets/d/1AbCdEfGhIjKlMnOpQrStUvWxYz1234567890/edit#gid=0
                                          └──────────── এই অংশটাই Sheet ID ────────────┘
   ```

   এখানে Sheet ID = `1AbCdEfGhIjKlMnOpQrStUvWxYz1234567890`

📝 **এই ID টি একটি নোটপ্যাডে লিখে রাখুন।**

---

## ধাপ ২: Sheet-এ হেডার ও কলাম সেট করুন

কোড অনুযায়ী **A থেকে F** পর্যন্ত ৬টি কলাম লাগবে। `Sheet1`-এর প্রথম সারিতে (Row 1) ঠিক এইভাবে লিখুন:

| কলাম  | Row 1 (Header) | অর্থ                                                 | কে লেখে                     |
| ----- | -------------- | ---------------------------------------------------- | --------------------------- |
| **A** | `Email`        | ইউজারের ইমেইল                                        | আপনি (ম্যানুয়ালি)          |
| **B** | `Machine ID`   | ডিভাইসের HWID (অটো লক হয়)                           | অ্যাপ (প্রথম অ্যাক্টিভেশনে) |
| **C** | `Last Login`   | সর্বশেষ লগইনের সময়                                  | অ্যাপ (অটো)                 |
| **D** | `Used`         | কতটি আর্টিকেল তৈরি হয়েছে                            | অ্যাপ (অটো)                 |
| **E** | `Quota`        | মোট কোটা (যেমন `100` বা `Unlimited`)                 | আপনি                        |
| **F** | `Expiry`       | মেয়াদ শেষের তারিখ (যেমন `2026-12-31` বা `Lifetime`) | আপনি                        |

### উদাহরণ ডেটা (Row 2 থেকে শুরু):

| A (Email)        | B (Machine ID) | C (Last Login) | D (Used) | E (Quota) | F (Expiry) |
| ---------------- | -------------- | -------------- | -------- | --------- | ---------- |
| user@example.com | _(খালি রাখুন)_ |                | 0        | 100       | 2026-12-31 |
| vip@example.com  | _(খালি রাখুন)_ |                | 0        | Unlimited | Lifetime   |

> ✅ **B কলাম খালি রাখুন** — প্রথমবার অ্যাক্টিভেট করার সময় অ্যাপ নিজেই ওই ইউজারের ডিভাইসের Machine ID সেখানে লিখে দেবে এবং লক করে দেবে।
>
> ✅ **D কলামে `0`** লিখে দিন, নাহলে খালি থাকলে কোড সেটাকে `0` ধরবে (সমস্যা নেই, তবে স্পষ্টতার জন্য ভালো)।
>
> ✅ **E = `Unlimited`** দিলে কোটা সীমা থাকবে না। সংখ্যা দিলে (যেমন `100`) সেই সংখ্যায় পৌঁছালে আর আর্টিকেল তৈরি হবে না।
>
> ✅ **F = `Lifetime`** দিলে মেয়াদ শেষ হবে না। তারিখ দিলে (`YYYY-MM-DD` বা `YYYY-MM-DD HH:MM:SS`) সেই তারিখের পর অ্যাক্সেস বন্ধ হবে।

---

## ধাপ ৩: Google Cloud-এ Service Account তৈরি করুন

1. [https://console.cloud.google.com/](https://console.cloud.google.com/) এ যান এবং লগইন করুন।
2. উপরের ড্রপডাউন থেকে একটি **Project** সিলেক্ট করুন (অথবা **New Project** তৈরি করুন)।
3. বাম মেনু থেকে **APIs & Services → Library** এ যান।
4. সার্চ বক্সে লিখুন **Google Sheets API** → সেটি খুলে **Enable** ক্লিক করুন।
5. এবার **APIs & Services → Credentials** এ যান।
6. **+ CREATE CREDENTIALS → Service account** ক্লিক করুন।
7. নাম দিন (যেমন `ez-writer-sheets`) → **Create and Continue** → বাকি ধাপ **Skip/Done**।
8. Credentials পেজে নতুন Service Account-টি দেখতে পাবেন। সেটিতে ক্লিক করুন।
9. উপরের ট্যাব থেকে **KEYS** → **ADD KEY → Create new key** → **JSON** সিলেক্ট করে **Create** ক্লিক করুন।
10. একটি `.json` ফাইল ডাউনলোড হবে। **এটি নিরাপদে রাখুন** — এটাই আপনার credentials।

---

## ধাপ ৪: Service Account-কে আপনার Sheet-এ অ্যাক্সেস দিন

1. ডাউনলোড করা JSON ফাইলটি Notepad দিয়ে খুলুন।
2. ভেতরে `"client_email"` নামের লাইনটি খুঁজুন। দেখতে এমন হবে:
   ```json
   "client_email": "ez-writer-sheets@your-project.iam.gserviceaccount.com",
   ```
3. এই ইমেইলটি কপি করুন।
4. আপনার Google Sheet-এ ফিরে যান → উপরে ডানদিকে **Share** বাটনে ক্লিক করুন।
5. কপি করা `client_email` টি পেস্ট করুন।
6. পারমিশন **Editor** সিলেক্ট করুন।
7. **"Notify people"** চেকবক্সটি **আনচেক** করুন (এটি রোবট অ্যাকাউন্ট, নোটিফিকেশন লাগবে না)।
8. **Share** ক্লিক করুন।

> ⚠️ এই ধাপটি বাদ দিলে অ্যাপে `403 Permission denied` এরর আসবে।

---

## ধাপ ৫: `settings.json` ফাইল প্রতিস্থাপন করুন

1. `f:\Amazon Tools\Ez_Writer_v3.32\ez_writer\` ফোল্ডারে যান।
2. বর্তমান `settings.json` ফাইলের একটি **ব্যাকআপ** নিন (যেমন `settings.json.bak`)।
3. ডাউনলোড করা JSON ফাইলটির **পুরো কনটেন্ট** কপি করে `settings.json`-এ পেস্ট করুন (অথবা ফাইলটি `settings.json` নামে ওই ফোল্ডারে কপি করে দিন)।

ফাইলের গঠন এমন হবে:

```json
{
  "type": "service_account",
  "project_id": "your-project-id",
  "private_key_id": "abc123...",
  "private_key": "-----BEGIN PRIVATE KEY-----\nMIIEv...\n-----END PRIVATE KEY-----\n",
  "client_email": "ez-writer-sheets@your-project.iam.gserviceaccount.com",
  "client_id": "1234567890",
  "auth_uri": "https://accounts.google.com/o/oauth2/auth",
  "token_uri": "https://oauth2.googleapis.com/token",
  "auth_provider_x509_cert_url": "https://www.googleapis.com/oauth2/v1/certs",
  "client_x509_cert_url": "https://www.googleapis.com/robot/v1/metadata/x509/...",
  "universe_domain": "googleapis.com"
}
```

> ✅ `settings.example.json` ফাইলটি শুধু উদাহরণ — এতে কাজ হবে না। আসল ডেটা `settings.json`-এ দিতে হবে।

---

## ধাপ ৬: Sheet ID এনক্রিপ্ট করে `app.py`-তে বসান

কোডে Sheet ID প্লেইন টেক্সটে রাখা হয় না — `_0x8f2()` ফাংশন দিয়ে এনক্রিপ্ট করা থাকে। তাই আপনাকে আপনার Sheet ID-টি একইভাবে এনক্রিপ্ট করতে হবে।

### পদ্ধতি A: Python দিয়ে (সহজ)

`f:\Amazon Tools\Ez_Writer_v3.32` ফোল্ডারে টার্মিনাল খুলে নিচের কমান্ডটি চালান (আপনার Sheet ID বসিয়ে):

```bash
python -c "
import base64
sheet_id = 'আপনার_Sheet_ID_এখানে_বসান'
k = 'ez_shield_v2_2026'
x = ''.join(chr(ord(c) ^ ord(k[i % len(k)])) for i, c in enumerate(sheet_id))
print(base64.b64encode(x.encode()).decode()[::-1])
"
```

আউটপুটে যে লম্বা স্ট্রিং আসবে সেটাই আপনার এনক্রিপ্টেড Sheet ID।

### পদ্ধতি B: PowerShell দিয়ে

```powershell
$sheetId = "আপনার_Sheet_ID_এখানে_বসান"
$k = "ez_shield_v2_2026"
$bytes = [System.Text.Encoding]::UTF8.GetBytes($sheetId)
$out = ""
for ($i = 0; $i -lt $bytes.Length; $i++) {
    $out += [char]($bytes[$i] -bxor [int][char]$k[$i % $k.Length])
}
$b64 = [Convert]::ToBase64String([System.Text.Encoding]::UTF8.GetBytes($out))
-join ($b64.ToCharArray())[($b64.Length-1)..0]
```

### এবার `app.py` আপডেট করুন

`ez_writer/app.py` ফাইলের **লাইন ৫৭** খুঁজুন:

```python
_SEC_S_ID = "=gTF2ciCdYRLuwiRcREdXQFHoZxWpYCByojCmwFA81XEExgLAAwI4kCG78DV" # Encrypted Sheet ID: 1EdkAQFldqzvNOL2jCpeAlOL7r7jfHFtnpITreucBZqg
```

এটিকে আপনার নতুন এনক্রিপ্টেড স্ট্রিং দিয়ে বদলে দিন:

```python
_SEC_S_ID = "আপনার_এনক্রিপ্টেড_স্ট্রিং_এখানে"
```

> 💡 কমেন্টে পুরনো Sheet ID লিখে রাখা ভালো প্র্যাকটিস নয় — আপনার নিজের ID-ও কমেন্টে না রাখাই নিরাপদ।

---

## ধাপ ৭: পুরনো অ্যাক্টিভেশন ক্যাশ মুছে ফেলুন

অ্যাপ আগের শিটের ডেটা ক্যাশ করে রাখে। নতুন শিট ব্যবহার করতে চাইলে পুরনো ক্যাশ মুছুন:

1. `f:\Amazon Tools\Ez_Writer_v3.32\ez_writer\` ফোল্ডারে `.activated` নামের ফাইল থাকলে **ডিলিট করুন**।
2. ব্রাউজারে Ez Writer খোলা থাকলে সেটি বন্ধ করুন (সেশন ক্যাশ ক্লিয়ার হবে)।
3. `run_ez_writer.bat` দিয়ে অ্যাপ আবার চালু করুন।

---

## ধাপ ৮: পরীক্ষা করুন

1. অ্যাপ চালু করুন → `http://127.0.0.1:5099` খুলবে।
2. অ্যাক্টিভেশন পেজে **আপনার শিটে থাকা একটি ইমেইল** দিয়ে অ্যাক্টিভেট করুন।
3. সফল হলে:
   - আপনার শিটের **B কলামে** ওই ইউজারের Machine ID অটো বসে যাবে।
   - **C কলামে** লগইনের সময় বসবে।
   - **D কলামে** আর্টিকেল তৈরি করলে সংখ্যা বাড়বে।
4. কোনো এরর এলে নিচের ট্রাবলশুটিং দেখুন।

---

## 🛠️ ট্রাবলশুটিং

| এরর / সমস্যা                                                    | কারণ                                    | সমাধান                                                                         |
| --------------------------------------------------------------- | --------------------------------------- | ------------------------------------------------------------------------------ |
| `Licensing server connection failed`                            | `settings.json` নেই বা ভুল JSON         | ধাপ ৫ আবার দেখুন, JSON সিনট্যাক্স ঠিক আছে কিনা যাচাই করুন                      |
| `403 Permission denied` / `The caller does not have permission` | Service Account-কে শিটে Share করা হয়নি | ধাপ ৪ আবার করুন (Editor পারমিশন)                                               |
| `Unable to parse range: Sheet1!A:F`                             | শিটের নাম `Sheet1` নয়                  | শিটের নাম `Sheet1` করুন, অথবা `app.py`-তে সব `Sheet1!` → আপনার শিটের নাম বদলান |
| `Email not found in our records`                                | ইমেইল শিটের A কলামে নেই                 | A কলামে ইমেইল ঠিকভাবে লিখুন (lowercase মিলিয়ে চেক হয়)                        |
| `Device Mismatch. Please contact support.`                      | অন্য ডিভাইসে অ্যাক্টিভেট হয়েছে         | শিটের B কলাম খালি করুন, তারপর নতুন ডিভাইসে আবার অ্যাক্টিভেট করুন               |
| `Subscription expired on ...`                                   | F কলামের তারিখ পার হয়ে গেছে            | F কলামে নতুন তারিখ বা `Lifetime` দিন                                           |
| `Quota exceeded (x/y)`                                          | D ≥ E                                   | E কলামে বড় সংখ্যা বা `Unlimited` দিন                                          |
| `Google Sheets API has not been used in project...`             | API enable করা হয়নি                    | ধাপ ৩-এর ধাপ ৪ (Enable Sheets API) করুন                                        |
| `invalid_grant` / `Invalid JWT Signature`                       | `private_key` ভাঙা/ভুল কপি হয়েছে       | JSON ফাইলটি সম্পূর্ণ কপি করুন, `\n` গুলো ঠিক আছে কিনা দেখুন                    |

---

## 📌 সংক্ষিপ্ত চেকলিস্ট

- [ ] নতুন Google Sheet তৈরি, শিটের নাম `Sheet1`
- [ ] A–F কলামে হেডার বসানো (Email, Machine ID, Last Login, Used, Quota, Expiry)
- [ ] Google Cloud-এ Sheets API Enable
- [ ] Service Account তৈরি + JSON key ডাউনলোড
- [ ] Service Account-এর `client_email` কে শিটে **Editor** হিসেবে Share
- [ ] JSON কনটেন্ট `ez_writer/settings.json`-এ সেভ
- [ ] Sheet ID এনক্রিপ্ট করে `app.py`-এর `_SEC_S_ID`-তে বসানো
- [ ] `.activated` ফাইল ডিলিট + ব্রাউজার সেশন ক্লিয়ার
- [ ] অ্যাপ রিস্টার্ট ও টেস্ট অ্যাক্টিভেশন

---

## 🔐 নিরাপত্তা টিপস

- `settings.json` (Service Account key) কখনো পাবলিক রিপো/শেয়ারে দেবেন না।
- শিটটি শুধু Service Account-এর সাথে Share করুন, "Anyone with the link" করবেন না।
- কোটা/এক্সপায়ারি বদলাতে হলে শুধু শিটে এডিট করুন — কোড টাচ করার দরকার নেই।
- নিয়মিত শিটের ব্যাকআপ নিন (File → Make a copy)।
