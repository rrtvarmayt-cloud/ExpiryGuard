# React + Vite

This template provides a minimal setup to get React working in Vite with HMR and some ESLint rules.

Currently, two official plugins are available:

- [@vitejs/plugin-react](https://github.com/vitejs/vite-plugin-react/blob/main/packages/plugin-react) uses [Oxc](https://oxc.rs)
- [@vitejs/plugin-react-swc](https://github.com/vitejs/vite-plugin-react/blob/main/packages/plugin-react-swc) uses [SWC](https://swc.rs/)

## React Compiler

The React Compiler is not enabled on this template because of its impact on dev & build performances. To add it, see [this documentation](https://react.dev/learn/react-compiler/installation).

## Expanding the ESLint configuration

If you are developing a production application, we recommend using TypeScript with type-aware lint rules enabled. Check out the [TS template](https://github.com/vitejs/vite/tree/main/packages/create-vite/template-react-ts) for information on how to integrate TypeScript and [`typescript-eslint`](https://typescript-eslint.io) in your project.

## API configuration

Set `VITE_API_URL` to the backend API base URL when building for deployment, for example:

```text
VITE_API_URL=https://api.example.com/api
```

If it is not set, the frontend uses `http://localhost:5000/api` for local development. Configure the backend's `CORS_ORIGINS` environment variable with the deployed frontend origin, such as `https://expiryguard.example.com`. Multiple allowed origins can be comma-separated. The backend defaults to the local Vite development origins.

## Backend deployment on Render

Attach a persistent disk mounted at `/var/data`, then set `DATABASE_PATH=/var/data/expiryguard.db`. To retain an existing local database, copy that database file onto the mounted disk at this path before starting the service; the local database is not bundled with deployments. Set the backend root directory to `backend` and use `gunicorn app:app` as the start command.
