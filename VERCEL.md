# Corporate Lakehouse on Vercel

Import the repository with the Other framework preset. The repository uses React and TypeScript for the workspace shell and registry. Vite builds the browser assets into dist/vercel. The build command and output directory are set in vercel.json. The ChatGPT Sites build remains available through npm run build.

## Vercel environment variables

- COE_WORKSPACE_PASSWORD — set a unique, high-entropy password. The workspace username is owner.
- UPSTASH_REDIS_REST_URL and UPSTASH_REDIS_REST_TOKEN — set these to the HTTPS REST URL and write token for an Upstash Redis database. Treat the token as a secret.
- AI_CONFIG_SEAL — a persistent 32-byte random key encoded as Base64, required if saving an inference key in Workspace settings. Generate with node -p "require('node:crypto').randomBytes(32).toString('base64')" and keep it in Vercel.
- COE_OWNER_EMAIL — optional owner label in the activity history.
- LLM_BASE_URL, LLM_MODEL and LLM_API_KEY — optional server-side default model settings.
- COE_REDIS_NAMESPACE — optional override when multiple tracker projects share the same Redis database. Production and preview are isolated by default.

Set variables for the deployment environment you plan to use and redeploy after saving them. Open /api/sign-in on the deployment URL, then sign in as owner when prompted. Configure AI under Workspace settings if needed.

The Vercel workspace uses its own Redis records. The existing ChatGPT Sites workspace uses its existing storage and sign-in. This deployment does not migrate workspace records or saved AI settings. Share the workspace password only with authorized managers. The frontend files contain the built-in demo examples and are served as static assets. Use Vercel Deployment Protection if the site itself must be restricted before the workspace sign-in.

## Validate locally

Run npm install, npm run check:web, npm run build:web, and npm test. Run node --test vercel-checks.mjs to exercise the Vercel adapter. For UI development, start npm start on port 4187 in one terminal and npm run dev:web in another.

