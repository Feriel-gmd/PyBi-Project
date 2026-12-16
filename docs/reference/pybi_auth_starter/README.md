# PyBI-Studio authentication starter

A starter for email/password registration, email verification, login, logout, password recovery,
and a FastAPI endpoint protected by Supabase-issued JWTs.

## Stack
- Static HTML/CSS/JavaScript frontend using `@supabase/supabase-js`
- FastAPI backend
- Supabase Auth
- JWT verification through Supabase JWKS (asymmetric signing keys)

This is an authentication starter, NOT the complete multi-user/cloud-storage migration.
Do not expose Supabase secret/service-role keys in the browser.

## 1. Create a Supabase project
1. Create a project at https://supabase.com/dashboard.
2. Open Project Settings -> API.
3. Copy the Project URL and publishable key (`sb_publishable_...`).
4. Open Authentication -> URL Configuration.
5. Set Site URL to `http://localhost:5500`.
6. Add these Redirect URLs:
   - `http://localhost:5500/auth/callback.html`
   - `http://localhost:5500/reset-password.html`
7. Open Authentication -> Providers -> Email and enable email confirmations.
8. Configure SMTP for production email delivery. Supabase's default email service is for limited testing.

## 2. Configure the frontend
Edit `frontend/config.js` and replace:
- `SUPABASE_URL`
- `SUPABASE_PUBLISHABLE_KEY`
- `API_BASE_URL` (leave as `http://127.0.0.1:8000` locally)

The publishable key is designed to be public. Never put a secret/service-role key here.

## 3. Configure the backend
From this folder:

Windows PowerShell:
```powershell
py -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
```

Edit `.env` and set `SUPABASE_URL` to the same project URL.
Use the same project URL in both frontend and backend.

Start API:
```powershell
uvicorn backend.main:app --reload
```

## 4. Start the frontend
Open another PowerShell terminal:
```powershell
py -m http.server 5500 --directory frontend
```
Open http://localhost:5500/login.html

Do not open HTML files directly with `file://`; use the local HTTP server.

## 5. Test the flow
1. Create an account on `signup.html`.
2. Check your email and click the verification link.
3. You should land on `/auth/callback.html`, then be sent to the app.
4. Log out and sign in again.
5. Test Forgot password and the reset link.
6. Visit `/app.html` while signed out; it should redirect to login.
7. While signed in, the app calls `GET /api/v1/auth/me`. The API validates the JWT.

## 6. Production checklist
- Host frontend on HTTPS and update Supabase Site URL + Redirect URLs to the real domain.
- Set a production SMTP provider.
- Set `SUPABASE_URL` in the backend deployment environment.
- Set `CORS_ORIGINS` to the exact production frontend origin(s), not `*`.
- Use asymmetric Supabase JWT signing keys and verify the JWKS endpoint works.
- Keep Supabase secret/service-role keys server-side only.
- Add database ownership checks and RLS before exposing project/dataset APIs.
- Add rate limiting, CAPTCHA/abuse controls, monitoring, backups, and account deletion policy.
- Never treat frontend route protection as authorization.

## Important scope limitation
This starter verifies identity, but it does not yet implement:
- PyBI project/dataset ownership or PostgreSQL schema migrations
- RLS policies for your application tables
- private cloud dataset uploads/downloads
- background job isolation
Those must be added before multi-user data is exposed.
