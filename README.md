# leavetime

Reads your roster calendar, works out when to leave home using live traffic, and gives you
a phone-friendly page plus a calendar feed for your iPhone.

## 1. Put it on GitHub

1. Create a **private** repository called `leavetime` on GitHub and push this folder to the `main` branch.
2. The workflow in `.github/workflows/docker.yml` builds the image on every push and publishes it to
   `ghcr.io/<your-username>/leavetime:latest`. Check the **Actions** tab for a green tick.
3. Your roster link and addresses never go in the repo: `config.toml` is git-ignored and the roster link is an environment variable.

## 2. Run it on Unraid

Because the repo is private, the image is private too. Do **one** of these:
- make the package public (GitHub profile, Packages, leavetime, Package settings, Change visibility). The image contains no personal data, or
- on Unraid, run `docker login ghcr.io` with a GitHub personal access token that has `read:packages`.

Then add the container:
- Copy `unraid/leavetime.xml` to `/boot/config/plugins/dockerMan/templates-user/` on the server, replace `YOUR_GITHUB_USERNAME`,
  then in the Docker tab choose **Add Container** and pick the `leavetime` template. Or use `docker-compose.yml` with the Compose Manager plugin.
- Fill in **Roster URL** (and the Google Maps key if you use it). Start the container.
- On first start it creates `/mnt/user/appdata/leavetime/config/config.toml` from the example with placeholder values.
  Open the page and tap **Settings** at the bottom to fill in your home address, the crew center and simulator addresses,
  buffer times and traffic source. Changes apply immediately, no restart needed.
- Open the container log. It prints your private page path: `/<secret-token>/`. Open `http://<unraid-ip>:8080/<secret-token>/`.

**Updating:** push to GitHub, wait for the build, then update the container in Unraid
(or use the *Auto Update Applications* plugin so it happens by itself).

## 3. Reach it from your iPhone

Put it behind HTTPS on your domain, for example Nginx Proxy Manager or a Cloudflare Tunnel pointing at port 8080.
Set `PUBLIC_URL=https://leave.yourdomain.com` so the page shows the right subscribe link.
The secret token in the URL is the only protection, so do not expose it over plain HTTP.

On the page, tap **Subscribe in Calendar**. Each duty becomes a "Leave home" event with an alert.
Add it to your Home Screen from Safari's share menu to use the page like an app.

**Heads up:** iOS decides how often a subscribed calendar re-fetches (often every few hours, not minutes).
The feed asks for 15 minutes, but the page is always live, so check it when traffic matters.

## Settings

The **Settings** page (link at the bottom of the main page) edits everything: addresses, buffer and safety times, alert lead time,
how the leave time is rounded (down to 5, 10 or 15 minutes, or not at all),
duty types (add, delete, reorder), traffic source and the roster link. Saved changes go to `settings.json` next to `config.toml`
and override it, so after your first save the Settings page is the place to change things.
The Google Maps key and (optionally) the roster link stay on the container as environment variables.

## Other notes

- Traffic estimates are recomputed every 6 h when the duty is more than 2 days away, hourly within 2 days, and every 15 min within 6 hours.
  This keeps Google API usage small.
- Events that match no profile are listed at the bottom of the page. Add a keyword to that duty type in Settings, or hide noise in Settings, Advanced.
- Local test without Docker: `pip install -r requirements.txt`, then
  `LEAVETIME_CONFIG=config.toml LEAVETIME_DATA=./data ROSTER_FILE=sample_roster.ics uvicorn server:app --port 8080`.