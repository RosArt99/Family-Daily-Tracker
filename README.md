# Family Daily Tracker

A private Odoo 17 setup for family, running in Docker and reachable
over [Tailscale](https://tailscale.com/) HTTPS as a home-screen app on iPhone. Not a generic
Odoo project — every screen is built for a phone.

## Highlights

**📷 Scan a barcode, done.** Point your phone's camera at a product in the store and it's on
the shopping list — or marked bought, or marked finished — in one tap. No typing, no searching
the catalog. First time you scan a barcode, [Open Food Facts](https://world.openfoodfacts.org/)
fills in the name, photo and nutrition facts automatically.

**⚖️ Step on the scale, see it in the app.** If you weigh in on a Xiaomi/Zepp Life smart scale,
your weight can sync itself: Zepp Life → Apple Health → an iPhone Shortcut → straight into your
weight graph. No manual entry, no mixing up who weighed in — each person's own Shortcut carries
their own key.

## Modules

### Languages
The code and the screens are written in **English**; every module ships Russian and Ukrainian
translations (`addons/*/i18n/ru.po`, `uk.po`). Three flags on the Home page switch your own
language (saved on your user): 🇬🇧 English, the rainbow flag for Russian, 🇺🇦 Ukrainian. The assistant
writes its messages in the language of the person they are for. To refresh the translations after
changing texts: export a module's `.pot` (`odoo --i18n-export=x.pot --modules=<module>`), merge it
into the `.po` files and fill in the new lines.

### `family_tracker` — Groceries + shared shell
- **Barcode scanning** (`/groceries/scan`): scan to add to the shopping list, scan again at
  checkout to mark it bought, scan once more when it's finished. Works from the phone camera in
  Safari (camera access needs HTTPS).
- **Product catalog** auto-filled from Open Food Facts: photo, Nutri-Score, full nutrition
  facts per 100 g/ml. Product photos download in the background so scanning stays fast.
  Open Food Facts never overwrites what you have on its own: when its name or kcal / protein / fat / carbs
  differ from yours (it is re-checked nightly, 40 products at a time, and on "Refresh"), you get a banner on
  Shopping List & Stock, a list under Groceries > Open Food Facts changes, and a side-by-side window with
  "Update from Open Food Facts" / "Keep what I have". Store-brand codes (8 digits starting with 2) are
  sometimes reused for different products in other countries, so look before you update.
- **Shopping list & stock**, kanban or list, with low-stock and essentials tracking.
- **Shopping List** (its own green Home tile): a plain checklist for the store, meant to replace a
  note on the phone. Lines are plain words ("milk", "garlic", "buckwheat" - whichever milk is on the
  shelf), with suggestions from what was written before; scanning a barcode adds a specific
  product instead. Tapping a line strikes it through in place with a green tick (tap again to undo);
  for a scanned product that also means bought (it goes In Stock, and scanning it In Stock at
  checkout ticks it too). Ticked lines stay until "Clear ticked" or the next day.
  The list is laid out by **store section**, in the order Ruslana walks through the store (Fruit &
  veg, Meat & fish, Dairy, Flour & baking, Eggs, Frozen, Pasta & grains, Water & drinks, then
  Sweets, Household, Other - reorder/rename under Groceries > Store sections). A word goes where it
  went last time; a new one ("куриные бедра", "garlic") is sorted by the assistant once and
  remembered; "⋮" on a line moves it (and that word from then on) to another section.
- The **shared shell** every other module plugs into: theme colours, the phone bottom tab bar,
  the Home page, and the PWA (`Add to Home Screen` on iPhone gives you a real app icon, no
  Safari chrome).

### `family_gym` — Gym & Fit
- **Weight**: log it by hand, or let the scale do it (see below). Last measurement, BMI and a
  bright history chart with a period picker; switch on a **plan curve** (set your goal, age,
  height and gym visits per week and it works out the kcal a day and draws the path to your
  target date) and/or your partner's line on the same chart.
- **Exercises**: one day at a time, like the Meals diary. Log an exercise right at the top
  (pick or type a new one, a row per set: weight and reps), mark that you were at the gym, and
  mark the day as a **Gym Day** and pick one or more kinds of training (Legs / Upper / Back / Cardio / Full body) even without logging
  exercises, and see the whole month as a calendar of squares: green on days you trained, labelled
  with the type (or the muscle groups of the exercises you did). A progress chart follows any exercise's best set.
- **Meals**: a food diary (breakfast/lunch/dinner/snacks) with calories and macros pulled from
  the product catalog; every food shows its protein / carbs / fat (P: C: F:) so you can see where
  the totals came from. "+" on a meal offers Groceries (with a barcode-scan button), My Saved Food
  and **Restaurants**: McDonald's, KFC, Burger King, Subway and Berlin Döner Kebap with their Polish
  menus (logos, kcal and macros per portion, menu combos). Under them a **History** of what you
  ate lately (from any source) adds it again with last time's amount. The **Me / other person**
  switch at the top opens the other's diary, so one of you can fill in what the other ate. Recipes
  can be filed under **categories** (Breakfast, Soups, ... - add, rename or delete your own): My Saved
  Food has a filter row, groups the dishes by category, and a tag button on each dish files it in one tap.
  can use **other recipes as ingredients** (crepes + a filling; change the filling and every dish
  using it follows) and can be edited right from the open recipe.
- **Recipes** (a Home tile of their own): the family's dishes without going Meals > + > My Saved Food -
  search, categories, add / edit / delete, and tap a dish to put it into today's diary (grams or
  servings, the meal - preselected from the time of day - and whose diary). The recipe form keeps an
  unsaved draft on the phone after every change: leave it without saving and the next time it opens
  with "Your unsaved changes are back" (or Discard).
- **Goals**: personal targets per person.

### `family_finance` — Finance
- **Overview**: one month at a glance - a card per person: their income minus what *they* paid
  ("Paid by" on every expense) and put aside = what is left of it, with where it went by category;
  grocery spending split into food and household, a 6-month trend and the crypto portfolio.
- **Expenses**: seven categories as big buttons - Groceries, Housing, Subscriptions, Restaurants,
  Personal care, Clothes, Car, Other. "+ Add expense" asks for the category first, then opens that category's
  entry window.
  - **Groceries**: just the receipt total plus how much of it was household items (cleaning
  supplies, toilet paper...); the rest counts as food. No per-product prices to type in. Pick the
  store, and attach photos of the receipt.
  - **Housing**: rent and utilities, counted in the month they are *for*, with receipt photos.
- **Income**: each payment as it arrives (salary varies), for each of you, in the currency you
  got it in (hryvnias, zlotys...). Both of you see everything, each can only edit their own.
- **Currencies**: books are in PLN; every entry (expenses, income, savings) can be in UAH/USD and is
  converted at the National Bank of Ukraine's official rate for the day (editable). The overview
  and limits always add up in zlotys.
- **Crypto** (a Finance tab and its own Home tile, in Binance yellow): BTC, ETH and XRP bought on the
  exchange, in US dollars. Total value, what was invested and the profit/loss; a chart of what you
  hold of each coin over time (BTC orange, ETH purple, XRP grey; 1M / 3M / 6M / All); every coin with
  its average price and **every purchase (lot) on its own** - a buy at 77 000 and one at 55 000 each
  show how far they are up or down. Prices come from Binance's public API (no key): refreshed when the
  screen opens (if older than 5 minutes) and every 6 hours; daily closes are stored for the chart.
  The fee Binance takes in the coin is subtracted from the amount held. Only Settings users (Rostyslav)
  can add, edit or delete purchases; everyone else sees them read-only.
  **From screenshot**: pick one or more screenshots of filled Binance buy orders and the assistant
  (Claude Haiku, reading the picture) adds each purchase - coin, amount, average price, fee, total,
  USDT/USDC, order type and number, time (taken as your local time). An order already recorded (same
  Order No.) is skipped; unfilled orders and other coins are refused with a note.
  **Sales**: you sell from one purchase (lot). "Sell" on a purchase opens a window that can be filled
  from a screenshot of the sell order; a sell screenshot dropped on "From screenshot" is matched to
  the one open purchase of exactly that amount. The profit of a sale (what came in after the fee,
  minus what that part of the purchase cost) is **realized profit**, shown under the portfolio value;
  value and P/L above it count only what is still held. A sold-out purchase is marked "Sold out".
  **Chart**: drag to move, pinch / mouse wheel to zoom, tap or hover for a day's values; green B and
  red S mark every buy and sell on its coin's line. Plain SVG, no chart library.
- Savings and Plans were taken off the menus (not used); their models and data are still there.
- **Limits**: monthly limits per category and for everything together; the overview turns
  amber at 80% and red when you go over.

### `family_ai` — Assistant (Claude)
- **Push notifications on the iPhone**: the bell in the assistant chat header turns them on for this phone
  (open Family from its home-screen icon, iOS 16.4+). It uses the web push Odoo's mail module
  already has, so there is no extra push service. "Тестовое уведомление" asks Claude for a hello and pushes it;
  tapping a notification opens the whole message, and "Сообщения" lists them all.
- **Evening protein tip** (19:00-21:00 your time, once a day, only when you logged something
  today and are 20 g+ below your protein goal): a realistic set of normal portions of what is
  **in stock at home** (best protein per kcal first, one protein shake at most), with grams, protein
  and kcal, keeping an eye on the calories you have left.
- **Finance, mid-month (the 15th)**: silent when all is fine; otherwise which categories are heading
  over their limit (or, without a limit, well above last month). Only groceries, restaurants and
  personal care are projected by pace - rent, subscriptions, clothes, car and other are paid in lumps
  and count as paid.
- **Finance, month report (the 1st)**: excellent / good / tight / in the red (decided by the
  share of income left after spending: 30% / 15% / 0%), main categories and what changed versus a
  fully tracked previous month, your own numbers, the plans being saved for, and one tip.
- **Chat** (the speech-bubble icon in the top bar, or "Спросить помощника" on Home): ask in plain
  words, it answers in the language of the question - "что у нас есть сладкого?", "есть безалкогольное пиво?", "сколько белка мне осталось?",
  "сколько потратили на рестораны в октябре?". Claude can read everything the app keeps, both people's (`READABLE` in `models/ai_chat_data.py`
  is the list; accounts, passwords, API keys and chats are not on it), and the database does the adding up. It can also
  write things down when you ask: a meal ("запиши 235 г творога на завтрак", also for the other person), a pack
  that is used up (In Stock -> Consumed), a gym visit with exercises, your weight, an expense, words for the shopping list. It asks when something is missing or looks
  wrong, and cannot delete or change records. One conversation per person, kept for 6 hours of quiet.
  It only talks about the family's own subjects (food, meals, weight, workouts, money, the app). Three layers in
  `models/ai_filter.py` and `ai_chat.py`: a short Haiku call sorts each question first and declines code, homework,
  trivia and so on; the assistant's instructions say the same; an answer that contains program code is withheld.
  If the first check cannot be made (API hiccup), the message goes through to the other two.
- One hourly cron runs it all; every message is sent once (`period_key`). To try one by hand:
  `env['family.ai.jobs'].run_now('protein' | 'forecast' | 'month', user_id)` in `odoo shell`.
- Messages are written in Russian by **Claude Haiku** (`claude-haiku-5-5`) from numbers the app
  computes itself, so the model never does the maths. Each of you only sees your own messages.
- The API key is read from `ANTHROPIC_API_KEY` (put it in `.env` next to `docker-compose.yml`).
  Without it the app keeps working and the assistant just stays quiet.

### Apple Pay payments (iPhone → Finance)
Paying with the phone leaves a draft in Finance; you confirm the category and only then it becomes an expense.
1. An iPhone Shortcuts automation "When any card is tapped" sends
   `POST /finance/payment {"merchant": ..., "amount": "24,50 zł", "card": ...}` with the same personal
   API key as the weight sync. Online payments do not fire it; a second automation "When I get a
   notification" on the Wallet app sends the notification for those:
   `{"from": "wallet", "title": ..., "subtitle": ..., "body": "PLN 5.00"}` (`"from": "bank"` for a bank's app). Reports of one payment (same amount within 5 minutes) are merged.
2. The category is what this shop was last time, else what you usually file that name under (stores,
   expense titles), else Claude Haiku's guess from the shop name. A push asks you to confirm.
3. **Payments to confirm** (from the push, or the banner on Overview / Expenses): pick the category
   and tap Add. Groceries become a bill, the rest an expense. Each of you sees only your own drafts.

The phone must reach the server (Tailscale on) when it pays.
See [`payment_sync.py`](addons/family_finance/controllers/payment_sync.py) and
[`finance_payment.py`](addons/family_finance/models/finance_payment.py).

### Automatic weight sync (Zepp Life → Odoo)
1. Zepp Life syncs your weigh-ins to **Apple Health**.
2. An **iPhone Shortcut** reads the latest Health weight sample and POSTs it to
   `/gym/weight`, authenticated with a personal Odoo API key (`res.users.apikeys`, scope
   `family_scale`) — so the server knows *who* weighed in from the key alone.
3. It runs automatically via an **Automation**: "When Zepp Life is Closed → Run Shortcut".
4. Re-sending the same weigh-in is safe: the endpoint recognises it by timestamp and skips the
   duplicate instead of creating a second entry.

See [`weight_sync.py`](addons/family_gym/controllers/weight_sync.py) for the endpoint.

### Gym visits from the club Wi-Fi
The gym is inside a mall, so a location trigger would fire for the whole mall. Instead an iPhone
Shortcuts automation watches the club's Wi-Fi: *When I join it* → `POST /gym/visit {"event":"join"}`
(same personal API key as the weight sync). The first join of a day starts the visit; further joins
the same day change nothing. There is no "leave" automation: on a weak signal the phone drops off
the Wi-Fi again and again, so leaving was unreliable (the server ignores `"leave"` if an old
automation still sends it), and the visit length is not tracked. Green squares in Exercises light up by themselves.
See [`visit_sync.py`](addons/family_gym/controllers/visit_sync.py).

## Running it

```bash
echo 'ANTHROPIC_API_KEY=sk-ant-...' >> .env   # optional, for family_ai
docker compose up -d --build
```

This starts Postgres and Odoo (`odoo:17.0` plus the `anthropic` package, see `Dockerfile`), with `addons/` mounted as extra addons and the
database `family_tracker_db`. First run: open `http://localhost:8069`, create the database, then
install **Family Daily Tracker** and **Family Gym & Fit** from Apps.

After changing any module code, upgrade it and restart:

```bash
docker compose exec odoo odoo -d family_tracker_db -u family_tracker,family_gym \
  --db_host=db --db_port=5432 --db_user=odoo --db_password=odoo --stop-after-init
docker compose restart odoo
```

### Phone access
Expose Odoo over HTTPS (e.g. `tailscale serve`) — the barcode scanner needs a secure context to
use the camera, and Safari is the only iOS browser that resolves a Tailscale MagicDNS name.
Open the site in Safari, then **Share → Add to Home Screen** for the "Family" app icon.

## What's not in this repo

- **Real data**: no database dump is committed. Bring your own via `docker compose up` and the
  Odoo installer, or restore a backup you keep outside the repo.
- **Secrets**: API keys, the Tailscale hostname and passwords live outside version control
  (`.gitignore` covers `.env`, `cookies.txt`, `*.sql.gz`).
