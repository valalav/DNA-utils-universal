# API Reference — DeepY V4

> **Backend:** FastAPI (`app.py`)  
> **Base URL:** `http://localhost:8000` (Docker: `:9004`)  
> **Last Updated:** 2026-03-10

---

## Endpoints

### `POST /api/predict/v3`

> ⚠️ **Naming quirk:** Endpoint называется `/v3`, но использует **V4 CatBoost** модели. Историческое наследие.

Предсказание гаплогруппы по STR-маркерам с Modal Arbitration.

**Request:**

```json
{
  "markers": {
    "DYS393": "13",
    "DYS390": "24",
    "DYS19": "14",
    "DYS391": "11",
    "DYS385": "11-14",
    "DYS426": "12"
  },
  "kit_number": "39626",
  "beam_width": 3
}
```

| Параметр | Тип | Required | Описание |
|----------|-----|----------|---------|
| `markers` | `object` | ✅ | STR-маркеры: `{"DYS393": "13", ...}` |
| `kit_number` | `string` | ❌ | Kit number для подгрузки доп. маркеров из БД |
| `beam_width` | `int` | ❌ | Ширина beam search (default: 1) |

**Response (200):**

```json
{
  "haplogroup": "R-M269",
  "confidence": 0.87,
  "method": "deepy_v4",
  "path": [
    {
      "node": "Root",
      "predicted": "R",
      "confidence": 0.95,
      "candidates": ["R", "J", "E", "I"],
      "probabilities": [0.95, 0.02, 0.02, 0.01],
      "arbitration": null
    },
    {
      "node": "R",
      "predicted": "R-M269",
      "confidence": 0.91,
      "candidates": ["R-M269", "R-M198"],
      "probabilities": [0.91, 0.09],
      "arbitration": {
        "type": "confirmed",
        "modal_candidate": "R-M269",
        "modal_distance": 2,
        "catboost_distance": 3,
        "threshold": 1.2
      }
    }
  ],
  "modal_top_candidates": [
    {"haplogroup": "R-M269", "distance": 2},
    {"haplogroup": "R-L21", "distance": 5}
  ],
  "markers_used": 37
}
```

**Arbitration types:**

| Type | Описание |
|------|---------|
| `confirmed` | CatBoost и Modal согласны |
| `modal_override` | Modal Scout переопределил CatBoost |
| `no_modal` | Нет модальных данных для класса |
| `null` | Первый шаг (Root), арбитраж не применяется |

---

### `POST /api/predict`

Legacy endpoint (V2). Простое предсказание без arbitration.

**Request:** Аналогичен `/api/predict/v3`.

**Response:** Упрощённый формат без `path` и `arbitration`.

---

### `GET /health`

Health check.

**Response:**

```json
{
  "status": "ok",
  "models_loaded": true,
  "v4_model": "deepy_v4_prod"
}
```

---

## Frontend Integration

Frontend вызывает предсказание через Next.js API proxy:

```
Frontend → POST /api/haplogroups/predict (Next.js middleware)
         → POST http://backend:9004/api/predict/v3 (FastAPI)
```

### Hook: `usePredictHaplogroup.ts`

```typescript
const { predict, loading, result, error } = usePredictHaplogroup();

// Вызов
await predict(markers);  // markers: Record<string, string>

// Результат
result.haplogroup    // "R-M269"
result.confidence    // 0.87
result.path          // [{node, predicted, confidence, arbitration}, ...]
```

---

## Обработка маркеров

Когда передан `kit_number`, backend:

1. Загружает маркеры из PostgreSQL (`fetch_kit_markers`)
2. **Мержит** с переданными `markers` (input приоритетнее)
3. Результирующий набор используется для предсказания

Это позволяет улучшить предсказание, даже если frontend передал только часть маркеров.

---

## Коды ошибок

| HTTP Code | Описание |
|-----------|---------|
| `200` | Успешное предсказание |
| `400` | Нет маркеров или невалидный формат |
| `404` | Kit number не найден в БД (при подгрузке) |
| `500` | Ошибка модели (модель не загружена, corrupted) |

---

## Связанная документация

- [DEEPY-V4-ARCHITECTURE.md](./DEEPY-V4-ARCHITECTURE.md) — Архитектура predictor/trainer
- [MODAL-ARBITRATION.md](./MODAL-ARBITRATION.md) — Логика арбитража
- [HAPLO-SERVICE-API.md](./HAPLO-SERVICE-API.md) — API Haplo Service (порт 9003)
