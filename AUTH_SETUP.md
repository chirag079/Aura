# Aura authentication setup

Aura uses Supabase Auth for email/password authentication. The frontend and API both need credentials from the same Supabase project.

## 1. Create a Supabase project

1. Create a free project at https://supabase.com/dashboard.
2. Open Project Settings → API.
3. Copy the Project URL and the publishable/anon key. Never use or expose the `service_role` key.

## 2. Configure Supabase Auth

In Authentication → URL Configuration:
- Set Site URL to your Vercel production domain, for example `https://aura-six-ochre.vercel.app`.
- Add that exact domain to Redirect URLs.
- For local development, optionally add `http://localhost:5173/**`.

Enable Email provider in Authentication → Providers. Email confirmation can remain enabled; new users will receive a confirmation email.

## 3. Configure Vercel

In the Aura frontend project → Settings → Environment Variables, add both variables for Production (and Preview if needed):

- `VITE_SUPABASE_URL`: Supabase Project URL
- `VITE_SUPABASE_ANON_KEY`: Supabase publishable/anon key

Keep the existing `VITE_API_URL` variable. Redeploy the frontend after saving.

## 4. Configure Render

In the `aura-api` service → Environment, add:

- `SUPABASE_URL`: same Supabase Project URL
- `SUPABASE_ANON_KEY`: same publishable/anon key

Save changes and wait for the API to restart. The API validates each bearer token against Supabase Auth; the service_role key is not needed.

## 5. Important limitations

- This adds authentication and verifies sessions, but the current in-memory analysis registry is not a durable multi-user data store. Jobs can disappear on restart and analysis ownership/isolation is not yet persisted. Do not treat this deployment as production-ready for sensitive recordings.
- Password reset email requests are implemented. A complete password-update screen after following the email link is a follow-up task.
- Configure Supabase email delivery and allowed redirect URLs before inviting users.
