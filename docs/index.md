# YSTR Matcher Documentation Index

Timestamp: 2026-04-08 (Europe/Moscow)

This folder belongs to the nested `DNA-utils-universal/` stack inside the larger `ystr-matcher` workspace. Use these docs together with the root `AGENTS.md`, because the root repo also contains separate top-level `str-matcher/` and `ftdna_haplo/` applications.

## What this subtree contains

`DNA-utils-universal/` is the nested full-stack environment for:
- backend API,
- PostgreSQL and Redis,
- CUDA predictor,
- nested frontend(s),
- and its own deployment/config documentation.

## Quick links

| Document | Purpose |
|----------|---------|
| [../AGENTS.md](../AGENTS.md) | Root repo boundaries and verified commands |
| [../CLAUDE.md](../CLAUDE.md) | Root repo operational notes |
| [./USER_GUIDE.md](./USER_GUIDE.md) | User-facing overview for the nested stack |
| [./API-REFERENCE-V4.md](./API-REFERENCE-V4.md) | Predictor API reference |
| [./PRODUCTION.md](./PRODUCTION.md) | Nested deployment notes |

## Verified runtime map for this subtree

| Service | Verified port/path | Source of truth |
|---------|--------------------|-----------------|
| Backend API | `http://localhost:9004/health` in Docker | `docker-compose.yml`, `backend/server.js` |
| PostgreSQL | `5432` | `docker-compose.yml` |
| Redis | `6379` | `docker-compose.yml` |
| CUDA predictor | host `8081` -> container `8000` | `docker-compose.yml`, root `str-matcher/src/middleware.ts` |
| Nested frontend | `3000` in Docker frontend service | `docker-compose.yml` |

## Known drift to keep in mind

- Some nested PM2-oriented docs/env files still point to backend `9005`, while Docker uses `9004`.
- Older docs still mention CUDA `8080`, but the current nested compose file exposes host `8081`.
- Predictor documentation across the repo mixes older V3/XGBoost references with newer V4/CatBoost docs.
- The root workspace has separate top-level app trees, so do not assume this subtree is the only deployment target.

## Health checks

```bash
curl http://localhost:9004/health
curl http://localhost:9003/api/health
```

## Recommended verification order

1. Start nested infrastructure: `cd DNA-utils-universal && sudo docker compose up -d`
2. Check backend health: `curl http://localhost:9004/health`
3. If the root haplo service is part of the workflow, check `curl http://localhost:9003/api/health`
4. Verify frontend API routing against the root middleware before debugging backend paths
