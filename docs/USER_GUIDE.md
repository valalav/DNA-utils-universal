# DNA-utils-universal User Guide

Verified: 2026-04-08 (Europe/Moscow)

This guide explains the current user-facing pieces of the nested `DNA-utils-universal/` stack inside the larger `ystr-matcher` workspace.

## What This Subtree Is

`DNA-utils-universal/` is not the whole repository. It is a nested full-stack subtree that contains:

- backend API
- PostgreSQL + Redis Docker stack
- CUDA predictor container
- a nested frontend on port `3000`
- subtree-specific docs and PM2 files

The root workspace also has its own frontend/haplo flow outside this subtree.

## Current Local Endpoints

| Component | Local address | Notes |
|---|---|---|
| Nested frontend | `http://localhost:3000` | Docker stack frontend |
| Backend API | `http://localhost:9004` | Source of truth from Docker/backend server |
| Haplo service used elsewhere in workspace | `http://localhost:9003` | Separate root-level service |
| PostgreSQL | `localhost:5432` | Internal data store |
| Redis | `localhost:6379` | Cache/queue support |
| CUDA predictor | `http://localhost:8081` | Host port mapped to container predictor |

## Start the Nested Stack

```bash
cd DNA-utils-universal
sudo docker compose up -d
```

Useful checks:

```bash
curl http://localhost:9004/health
curl http://localhost:9003/api/health
```

## Main User Workflows

### 1. Search and compare STR profiles

Depending on which frontend you open, the workspace can expose search functionality through either:

- the **root frontend** in `str-matcher/` on `3001`, or
- the **nested frontend** in this subtree on `3000`

The actively verified backend profile routes are under:

- `POST /api/profiles/find-matches`
- `GET /api/profiles/:kitNumber`
- `GET /api/profiles/stats/database`

Older docs mentioning `/api/search`, `/api/samples/:kitNumber`, or `/api/database/statistics` are stale for the current backend route layout.

### 2. Haplogroup lookups

The haplo service exposes endpoints under `/api`, including:

- `/api/health`
- `/api/haplogroup-path/:haplogroup`
- `/api/check-subclade`
- `/api/batch-check-subclades`
- `/api/autocomplete`

### 3. Haplogroup prediction

Prediction-related documentation in this repository is in transition. `CHANGELOG.md` currently describes DeepY V4 / CatBoost-related work and notes that `/api/predict/v3` is wired to V4 models in the current repo notes.

Because predictor docs are mid-transition, treat the current runtime and repo changelog as stronger than older V3-only prose.

## Data and Admin Actions

Some profile-management actions exist in the UI and backend, but operational write access and security behavior are currently part of tracked follow-up work. User docs should not promise unrestricted admin mutation paths without confirming the current auth model.

## Known Drift

Keep these caveats in mind while using the subtree docs:

- backend docs may still mention `9005`, but the nested Docker/backend flow is verified at `9004`
- CUDA docs may still mention `8080`, while current host mapping is `8081`
- some older docs mix root and nested architecture as if they were one deployment surface
- some healthcheck examples in older nested docs target `/api/health` from the frontend container in ways that should be treated cautiously until verified against the actual service path

## Recommended Verification Order

1. Start Docker stack
2. Confirm backend health on `9004`
3. Confirm haplo health on `9003/api/health`
4. Open the intended frontend (`3000` nested or `3001` root)
5. Only then troubleshoot route-level behavior
