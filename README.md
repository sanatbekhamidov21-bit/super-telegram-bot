# Super Telegram Bot 🚀

O'zingiz uchun kanal boshqaruvi, shaxsiy akkount avto-javob (Userbot), kunlik rasm+matn post generatori hamda referal + majburiy obuna + yopiq kanal/darslar tizimini birlashtirgan Telegram bot.

## Imkoniyatlar
1. **Kanal boshqaruvi va Broadcast (`/admin`):**
   - Bot orqali istalgan matn, rasm, video yoki faylni asosiy kanalga joylash.
   - Bot foydalanuvchilarining barchasiga ommaviy xabar (broadcast) yuborish.
2. **Shaxsiy akkount (Telethon Userbot):**
   - Shaxsiy lichkangizga yozgan odamlarga belgilangan vaqt oralig'i (cooldown) bilan avtomatik javob berish.
   - Bot admin paneli orqali shaxsiy akkountingiz nomidan boshqalarga (`@username` yoki ID ga) xabar yuborish.
3. **Kunlik rejalashtirilgan post + Rasm:**
   - Har kuni belgilangan vaqtda (`DAILY_POST_TIME`) `data/post_templates.json` dan post tayyorlaydi va `Pillow` orqali 1080x1080 chiroyli rasm chizib, sizga tasdiqlash uchun (yoki avtomatik) yuboradi.
   - *Keyinchalik `services/content_generator.py` ichiga Gemini yoki OpenAI API ulash oson.*
4. **Konkurs, Referal, Majburiy obuna va Yopiq darslar:**
   - Majburiy obunani tekshirish (`get_chat_member`).
   - Har bir foydalanuvchiga unikal referal link (`?start=ref_ID`). Do'sti kanalga obuna bo'lgandagina hisoblanadi.
   - Maqsad (`REFERRAL_GOAL`) bajarilganda yopiq kanalga **1 martalik kirish linki** (`member_limit=1`) va admin paneldan yuklangan bepul darslar avtomatik yuboriladi.

---

## O'rnatish va ishga tushirish

### 1. Kutubxonalarni o'rnatish
```powershell
cd super_telegram_bot
py -m venv venv
.\venv\Scripts\activate
pip install -r requirements.txt
```

### 2. `.env` faylini sozlash
`.env.example` faylidan nusxa olib `.env` yarating:
```powershell
copy .env.example .env
```
So'ng `.env` ichiga quyidagilarni kiriting:
- `BOT_TOKEN` — [@BotFather](https://t.me/BotFather) dan olingan token.
- `ADMIN_IDS` — o'zingizning Telegram ID raqamingiz ([@userinfobot](https://t.me/userinfobot) dan bilishingiz mumkin).
- `MAIN_CHANNEL_ID` va `MAIN_CHANNEL_URL` — asosiy kanalingiz ID si (`-100...`) va havolasi. Botni bu kanalga **Admin** qiling!
- `PRIVATE_CHANNEL_ID` — g'oliblarga beriladigan yopiq kanal ID si. Botni bu kanalga ham **Admin** qiling (kamida *Invite users via link* huquqi bilan).

### 3. (Ixtiyoriy) Shaxsiy akkountni (Userbot) ulash
1. [my.telegram.org](https://my.telegram.org) saytidan **API development tools** orqali `TG_API_ID` va `TG_API_HASH` oling.
2. `.env` ga `TG_API_ID` va `TG_API_HASH` ni yozing.
3. Bir marta tizimga kiring (telefon raqam va Telegramdan kelgan kodni kiritasiz):
   ```powershell
   py userbot_login.py
   ```
4. `.env` da `ENABLE_USERBOT=true` qiling.

### 4. Botni ishga tushirish
```powershell
py bot.py
```

## Kunlik post shablonlarini tahrirlash
`data/post_templates.json` faylini ochib, o'zingizning mavzularingizga mos postlarni qo'shishingiz yoki tahrirlashingiz mumkin.
