# SpeakHire Web

Website for AI-based English interview practice with:

- SEO landing page
- login and signup flow
- protected dashboard for interview speaking practice
- Gemini-backed coaching when `GEMINI_API_KEY` is available
- local fallback coach when AI is unavailable
- browser microphone support
- saved practice history
- free plan and `Rs 199 / month` Pro plan
- Render deployment config included

## Run locally

From `C:\Users\nalam\Documents\pythonclass\speakhire_web`:

```powershell
py app.py
```

Then open:

```text
http://127.0.0.1:5000
```

The app automatically reads `.env` from this folder or the parent project folder.

## Deploy on Render

This project now includes [render.yaml](/C:/Users/nalam/Documents/pythonclass/speakhire_web/render.yaml) for a Render web service.

1. Push `speakhire_web` to GitHub.
2. In Render, create a new Blueprint or Web Service from that repo.
3. Render build command:

```text
pip install -r requirements.txt
```

4. Render start command:

```text
gunicorn -b 0.0.0.0:$PORT app:app
```

5. Set these environment variables in Render:

```text
GEMINI_API_KEY=your_key_here
SITE_URL=https://your-render-or-custom-domain
GOOGLE_SITE_VERIFICATION=your_google_verification_code
DATABASE_PATH=/var/data/speakhire.db
```

The included `render.yaml` also configures a persistent disk at `/var/data` so login data and practice history are not lost on redeploy.

## Helpful environment variables

```text
GEMINI_API_KEY=your_key_here
FLASK_SECRET_KEY=change_this_for_production
SITE_URL=https://your-domain.com
GOOGLE_SITE_VERIFICATION=your_google_verification_code
```
