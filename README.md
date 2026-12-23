# leavetime

Reads your roster calendar, works out when to leave home using live traffic, and shows it on a
phone-friendly dashboard with a route map. It also gives you a calendar feed for your iPhone.

## 1. Put it on GitHub

1. Create a **private** repository called `leavetime` on GitHub and push the contents of this folder to the `main` branch
   (files at the top level of the repo, including the hidden `.github` folder).
2. The workflow in `.github/workflows/docker.yml` builds the image on every push and publishes it to
   `ghcr.io/<your-username>/leavetime:latest`. Check the **Actions** tab for a green tick.
3. Your roster link, addresses and password never go in the repo.

## 2. Run it on Unraid

Because the repo is private, the image is private too. Do **one** of these:
- make the package public (GitHub profile, Packages, leavetime, Package settings, Change visibility). The image contains no personal data, or
- on Unraid, run `docker login ghcr.io` with a GitHub personal access token that has `read:packages`.

Then add the container:
- Copy `unraid/leavetime.xml` to `/boot/config/plugins/dockerMan/templates-user/`, replace `YOUR_GITHUB_USERNAME`,
  and choose **Add Container** in the Docker tab. Or use `docker-compose.yml` with the Compose Manager plugin.
- Fill in the **Roster URL**. Optionally set a **Password** (see below) and the **Google Maps API key**.
- Start it, open the address of the container and sign in.

**Updating:** push to GitHub, wait for the build, then update the container in Unraid
(or use the *Auto Update Applications* plugin).

## 3. Signing in

Open `http://<unraid-ip>:8080/` (or your domain) and sign in with your password.
- If you set the **Password** variable on the container, that is your password.
- Otherwise a password is generated on first start and printed **once** in the container log.
  Change it in Settings, Password.

Behind HTTPS on your domain (Nginx Proxy Manager or a Cloudflare Tunnel pointing at port 8080, with
`PUBLIC_URL=https://leave.yourdomain.com` set) you simply go to `https://leave.yourdomain.com`.
You stay signed in for 60 days on that device. Too many wrong passwords block that address for a few minutes.

## 4. The iPhone calendar

Tap the gear icon at the top right of the dashboard, then **Subscribe in Calendar**.
Each duty becomes a **"Leave home"** event with an alert, plus a **"Wake up and get ready"** event
(when you need an alarm) or a **"Get ready"** event (when you would already be awake). That event runs from the alarm or
the start-getting-ready time until the leave time, with an alert when it starts. You can switch the get-ready events off
in Settings, Calendar feed. Calendar subscriptions can't log in with a password,
so the feed uses its own secret link (shown in the same menu). Anyone with that link can see your leave times,
so keep it private. It lives at `/<token>/leave.ics` and the token is in `/data/token`.

**Heads up:** iOS decides how often a subscribed calendar re-fetches (often every few hours, not minutes).
The feed asks for 15 minutes, but the dashboard is always live.

## 5. Dashboard and settings

- **Leave time** for your next duty with a countdown that ticks on its own (and reloads fresh data when you come back to the app after a few minutes), plus **Set alarm at** or **Start getting ready at** (see below), report time and drive time.
- **Route map** with expected traffic along the route (green flowing, orange slow, red heavy). Switch between the traffic
  expected at your leave time and the traffic right now. With the Google traffic source this is the real route;
  in test mode it is a demo line. The map uses OpenStreetMap tiles and Leaflet, loaded in your browser.
- **Settings** (gear menu, All settings) is split into collapsible sections, each with a one-line summary of its current
  values so you can see the state without opening it: Home and roster, Getting up, Duty types, Traffic and timing,
  Calendar feed, Notifications, Password and Advanced (which has the timezone dropdown). The gear menu's Notifications link opens that section directly,
  and the Save button stays at the bottom of the screen. Changes apply immediately and are saved in `settings.json`
  next to `config.toml`.

### Alarm and getting ready

Three settings: your usual wake-up time on days off, the minutes you need to wake up after the alarm, and the minutes you
need to get ready before leaving.
1. Start getting ready = leave time minus the getting-ready time.
2. You only count as awake at your usual wake-up time **plus** the wake-up time.
3. If you would still be waking up when you need to start getting ready, it shows **Set alarm at** (start minus the
   wake-up time). Otherwise it shows **Start getting ready at**.

Example (usual wake-up 08:30, 15 min to wake up, 30 min to get ready): leave 08:45 gives start 08:15, which is before
08:45, so you see "Set alarm at 08:00". Leave 14:00 gives "Start getting ready at 13:30".

### Duty types and keywords

Each duty type has a name, keywords (comma separated, case doesn't matter, whole words) and one of three ways to match:
the title **contains** a keyword, **starts with** a keyword, or starts with a keyword and the **next word is the label**
(so `Aanmelden KL681` shows `KL681`). Types are checked top to bottom, the first match wins.
A custom regular expression is still available under *Custom pattern (advanced)*.

## 6. Notifications

Push notifications to your iPhone, no extra app or service needed. Turn them on in **Settings, Notifications**
(also in the gear menu). They only work over **HTTPS** (your domain) and once the page is a Home Screen app:

1. Open your site in **Safari** on the iPhone (iOS 16.4 or later), tap **Share**, then **Add to Home Screen**.
2. Open **Leave** from the Home Screen. It has its own login, so sign in again.
3. Go to Settings, Notifications, tap **Turn on for this device**, allow notifications, then **Send a test notification**.

What you can receive (each can be switched off, times are adjustable):
- **Evening reminder** at 20:00 the evening before: "Set your alarm for 03:50 tomorrow" (or "Start getting ready at 13:30").
- **Time to start getting ready**.
- **Time to leave**, a few minutes before the leave time.
- **Leave time changed** when traffic or a roster change moves the leave time by 10 minutes or more after you were told.

Each message is sent once, even if the server restarts. Messages that arrive too late to be useful are skipped.
The server keeps a private key in `/data/vapid_private.pem` and the registered devices in `/data/push_subscriptions.json`.
Set `PUBLIC_URL=https://...` (or `VAPID_SUBJECT=mailto:you@example.com`) so push services get a valid contact address.
Notifications arrive through Apple's push service, so they carry only the short message text.

## Other notes

- Traffic estimates are recomputed every 6 h when a duty is more than 2 days away, hourly within 2 days, and every 15 min
  within 6 hours. The map only asks for a route when you open the dashboard or press a button, and results are cached
  for a few minutes (the map route uses the Routes API's traffic-on-route feature, a slightly pricier call).
- Events that match no duty type are listed at the bottom of the dashboard.
- Local test without Docker: `pip install -r requirements.txt`, then
  `LEAVETIME_CONFIG=config.toml LEAVETIME_DATA=./data ROSTER_FILE=sample_roster.ics uvicorn server:app --port 8080`.