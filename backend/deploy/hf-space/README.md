---
title: HaorWatch API
emoji: 🛰️
colorFrom: blue
colorTo: green
sdk: docker
app_port: 7860
pinned: false
---

# HaorWatch API — Hugging Face Space

FastAPI backend for HaorWatch AI (Sentinel-1 flood extent + agricultural exposure),
packaged as a Docker Space for demonstration/testing.

This Space runs a self-contained stack inside one container: PostgreSQL 16 +
PostGIS (data under `/data`, restored from the bundled seed dump or initialised
via Alembic), the HaorWatch U-Net bundle, and the API on port 7860.

It is an observational flood-monitoring service: detected water is not
confirmed flooding, cropland overlap is **potential exposure**, not crop damage,
and prediction scores are not calibrated flood probabilities.

Required Space secrets for live runs (operator-triggered):

- `GOOGLE_EARTH_ENGINE_PROJECT` (live Sentinel-1 export)
- `OPERATOR_API_KEY` (protects the write endpoints)
- `CORS_ORIGINS` (comma-separated frontend origins, e.g. the Vercel URL)
- optional: `GEMINI_API_KEY`, `GEMINI_MODEL`, `LLM_PROVIDER`

The database inside the Space is a demo instance; for production, point
`DATABASE_URL` at a managed PostGIS database.
