# SaveMate – Vercel එකට deploy කරන විදිහ

## 1. GitHub එකට අලුත් code එක දැමීම
`web_ui/node_modules` repo එකෙන් අයින් වෙන්න ඕන, ඒ නිසා පරණ files මකලා අලුත් ඒවා දාන්න.

    git clone https://github.com/ioshandev/SaveMate
    cd SaveMate
    git rm -r -q .
    # zip එකේ SaveMate folder එක ඇතුළේ තියෙන හැම දෙයක්ම මේ folder එකට copy කරන්න
    git add -A
    git commit -m "Fix Vercel deployment"
    git push

## 2. අවශ්‍ය දේවල්
- **BOT_TOKEN** – Telegram එකේ @BotFather ගෙන්.
- **DATABASE_URL** – supabase.com එකේ free project එකක් හදලා Connect → "Transaction pooler" URI එක (password එකත් ඇතුළත් කරන්න). Tables ඉබේම හැදෙනවා.
- **ADMIN_PASSWORD** – dashboard එකට ඔයා හිතන දිග password එකක්.

Optional: `ADMIN_IDS` (ඔයාගේ Telegram ID, bot එකේ /admin සඳහා), `AI_API_KEY` (AI chat ඕන නම් විතරක්).

## 3. Vercel
1. Add New → Project → SaveMate repo එක.
2. **Root Directory** හිස්ව (repo root) තියන්න. `web_ui` තෝරන්න එපා.
3. ඉහත Environment Variables දාලා Deploy.

## 4. Bot එක connect කිරීම
Production domain එක open කරලා password එකෙන් log වෙලා **Connect bot** ඔබන්න. ඊට පස්සේ Telegram එකේ `/start`.

Vercel → Settings → Deployment Protection නිසා production domain එක login ඉල්ලනවා නම් Telegram එකට bot එකට message යවන්න බැහැ; production එකට protection off කරන්න.

## Vercel එකේ සීමා
- Video tools වලට FFmpeg ඕන. ඒවා Docker/VPS එකක විතරයි වැඩ කරන්නේ.
- YouTube / TikTok / Instagram links වලට විස්තර විතරයි පෙන්වන්නේ. Download වෙන්නේ direct media file links විතරයි (20MB–49MB Telegram සීමා).
- Image tools වලට 20MB දක්වා files.

## Local / Docker
`python main.py` (polling) තවම වැඩ කරනවා. ඒක run කළොත් Vercel webhook එක අයින් වෙනවා; ආයෙත් **Connect bot** ඔබන්න.
