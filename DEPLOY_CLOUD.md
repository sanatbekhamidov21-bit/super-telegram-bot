# Botni 24/7 Serverga Joylash Qo'llanmasi 🚀

Bot doimiy ishlashi uchun Git repozitoriyasi, `Dockerfile`, `railway.toml`, `render.yaml` va `deploy_vps.sh` fayllari tayyorlab qo'yildi.

> ⚠️ **ENG MUHIM QOIDA:** Serverda botni ishga tushirganingizdan keyin **kompyuterdagi lokal botni to'xtating**! Bitta `BOT_TOKEN` bir vaqtda ikkita joyda ishlasa Telegram `Conflict` xatosini beradi.

---

## 1-variant: Railway.app ga qo'yish (Eng qulay bulutli server — baza saqlanadi!)

### 1-qadam: Kodni GitHub ga yuklash
PowerShell da quyidagi buyruqni bering (GitHub CLI orqali avtomatik yopiq repo ochib yuklaydi):
```powershell
cd c:\Users\user\Downloads\super_telegram_bot
gh auth login
gh repo create super-telegram-bot --private --source=. --remote=origin --push
```
*(Yoki GitHub.com saytida qo'lda yangi **Private** repository yaratib, `git remote add origin <URL>` va `git push -u origin main` qiling.)*

### 2-qadam: Railway da ishga tushirish
1. [railway.app](https://railway.app) ga GitHub orqali kiring.
2. **New Project → Deploy from GitHub repo** → `super-telegram-bot` ni tanlang.
3. **Variables** bo'limiga quyidagi o'zgaruvchilarni kiriting:
   - `BOT_TOKEN` = *(sizning BotFather tokeningiz)*
   - `ADMIN_IDS` = `6613269992`
   - `MAIN_CHANNEL_ID` = `-1003540358052`
   - `MAIN_CHANNEL_URL` = `https://t.me/generalenglishwithsanatbek`
   - `PRIVATE_CHANNEL_ID` = `-1003540358052`
   - `REFERRAL_GOAL` = `3`
   - `TIMEZONE` = `Asia/Tashkent`
4. **Doimiy baza (Volume) ulash (juda muhim!):**
   - Railway servisida **Settings → Volumes → Add Volume** bosing.
   - Mount path sifatida **`/app/data`** kiriting. Shunda yuklagan videodarslar, qo'llanmalar, testlar va foydalanuvchilar qayta deploy da ham o'chib ketmaydi!
5. **Deploy** tugmasi bilan bot 24/7 ishga tushadi!

---

## 2-variant: Render.com (Bepul rejim)
1. Yuqoridagi 1-qadam bilan kodni GitHub ga yuklang.
2. [render.com](https://render.com) ga kiring → **New → Web Service** (yoki **Blueprint**).
3. Repository ni tanlang (`render.yaml` va `Dockerfile` avtomatik ishlaydi).
4. **Environment Variables** ga yuqoridagi kalitlarni kiriting va **Create Web Service** bosing.
5. Render Free rejimi 15 daqiqada uxlab qolmasligi uchun [uptimerobot.com](https://uptimerobot.com) da har 5 daqiqada `https://SIZNING-LINK.onrender.com/health` ni tekshiruvchi bepul monitor qo'shing.
   *(Eslatma: Render Free rejimida doimiy disk yo'q — servis qayta ishga tushsa `bot.db` yangilanadi, shuning uchun yuklangan videolar ko'p bo'lsa Railway Volume yoki VPS tavsiya etiladi.)*

---

## 3-variant: Shaxsiy Ubuntu VPS server (Eng ishonchli va arzon 24/7)
1. Ubuntu VPS (Hetzner / Contabo / DigitalOcean / Timeweb) ga SSH bilan kiring: `ssh root@IP_MANZIL`
2. Kodni yuklang va `deploy_vps.sh` ni ishga tushiring:
   ```bash
   git clone https://github.com/SIZNING_USERNAME/super-telegram-bot.git
   cd super-telegram-bot
   cp .env.example .env
   nano .env   # BOT_TOKEN va ID larni kiriting (Ctrl+O, Enter, Ctrl+X)
   chmod +x deploy_vps.sh
   ./deploy_vps.sh
   ```
3. Tayyor! `systemd` servisi botni 24/7 ushlab turadi, server qayta yonsa ham bot o'zi avtomatik ishga tushadi.
