# Projukti Reels — A-to-Z Professional Facebook Page Setup Guide

Complete blueprint to create, brand, optimize, and connect the **Projukti Reels** Facebook Page for daily automated tech/AI/gadget Reels.

---

## 1. Basic Page Identity (Copy-Paste Ready)

| Field | Value |
|---|---|
| **Page Name** | `Projukti Reels` |
| **Username / Handle** | `@projuktireels` (fallback: `@projuktireelsbd` or `@projuktireelsofficial`) |
| **Primary Category** | `Science, Technology & Engineering` |
| **Secondary Categories** | `Digital Creator`, `Media/News Company` |
| **Bio (101 chars max)** | `Daily Tech, AI & Gadget Breakdowns in Bangla ⚡ Smart Explainers & Real Demos. 🇧🇩` |
| **Action Button (CTA)** | `Watch Video` (links to Reels tab or YouTube channel) or `Send Message` |

---

## 2. Full Page "About" & Intro Details

### Page Intro / Description
> **Projukti Reels** — বাংলাদেশের সবচেয়ে সহজ ও আধুনিক টেক, এআই (AI), এবং গ্যাজেট এক্সপ্লেইনার রিলস স্টুডিও।  
> প্রতিদিন মাত্র ৬০ সেকেন্ডে জেনে নিন নতুন এআই টুলস, স্মার্টফোন, হার্ডওয়্যার প্রজেক্ট, এবং টেক দুনিয়ার সব ভাইরাল আপডেট — সহজ বাংলায় ও হাই-কোয়ালিটি ভিজ্যুয়ালসহ।
>
> Daily 60s Bangla + English explainers on AI, Gadgets, Tech News & DIY Engineering.

### Contact & Transparency
- **Website:** Your YouTube Shorts channel URL or store/website URL (e.g. `https://youtube.com/@projuktireels`)
- **Email:** Dedicated brand email (e.g. `contact.projuktireels@gmail.com`)
- **Location / Hours:** `Dhaka, Bangladesh` · `Always open`
- **Page Transparency:** Link the Page to your **Meta Business Portfolio** (e.g., `Unique Store Bd` or a dedicated `Projukti Reels` portfolio) so you can use Meta Business Suite & System User API tokens.

---

## 3. Branding Assets (Generated & Ready)

| Asset | Recommended FB Size | Local Path |
|---|---|---|
| **Profile Picture (Logo)** | `1080×1080` (1:1, displays circular) | `assets/branding/projukti_reels_logo.png` |
| **Cover Photo (Banner)** | `1640×924` / 16:9 (center-safe for mobile & desktop) | `assets/branding/projukti_reels_cover.png` |

> **Tip:** When uploading the Cover Photo on desktop, check the mobile preview so the "PROJUKTI REELS" text stays centered and clear of the bottom-left circular profile icon.

---

## 4. Pinned Welcome Post (First Post Before Automation)

Post this once right after setting up the logo and cover photo, then **Pin to Top**:

```text
🚀 স্বাগতম Projukti Reels-এ!

এখানে প্রতিদিন পাবেন:
⚡ AI ও নতুন টেকনোলজির সহজ বাংলা ব্যাখ্যা
📱 স্মার্টফোন, গ্যাজেট ও প্রোডাক্টিভিটি টিপস
🛠️ হার্ডওয়্যার, কোডিং ও ফিউচার টেক ব্রেকডাউন

কোন টপিকে পরের রিল দেখতে চান? কমেন্টে জানান 👇
ফলো দিয়ে সাথেই থাকুন!

#ProjuktiReels #TechBangla #AI #Gadgets #ReelsBangladesh
```

---

## 5. Content Strategy & 5x Daily Schedule (Asia/Dhaka)

Your studio is configured for **5 Reels/day** with natural 15-minute jitter:

| Slot | Time (BD) | Content Style (`visual_style`) | Best Topic Focus |
|---|---|---|---|
| **Slot 1** | `09:30` | `explainer_clone` | Morning AI / Tech News Breakdown |
| **Slot 2** | `13:00` | `blueprint_workbench` | How-It-Works / Hardware / Architecture VFX |
| **Slot 3** | `16:30` | `explainer_clone` | Smartphone / Gadget Comparison & Specs |
| **Slot 4** | `19:30` | `blueprint_workbench` | Viral Engineering / Coding / Tool Deep-Dive |
| **Slot 5** | `22:00` | `explainer_clone` | Night Debate Hook / Future Tech Story |

### Core Hashtag Set (Rotate 4–6 per Reel)
`#ProjuktiReels #TechBangla #Bangladesh #Reels #AI #SmartGadgets #TechNews`

---

## 6. Connect `Projukti Reels` Page to Your Local Studio

1. Open **Meta Graph API Explorer**: `https://developers.facebook.com/tools/explorer/`
2. Select your Meta App and grant permissions:
   - `pages_show_list`
   - `pages_read_engagement`
   - `pages_manage_posts`
3. Click **Generate Access Token** and authorize the new **`Projukti Reels`** Page.
4. Open your local Studio: `http://127.0.0.1:3000/settings` → **Social Connect & Daily 5x** tab.
5. Paste your **Meta App ID**, **App Secret**, and the **User Token**, then click **"Connect All My Facebook Pages"**.
6. Click **"Enable Daily 5x Automation"** and switch `PUBLISH_MODE` to `live` when ready to auto-post!
