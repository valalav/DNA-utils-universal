# DeepY V4 Architecture

> **Status:** Production (Feb 2026)  
> **Engine:** CatBoost (migrated from XGBoost V3)  
> **Models:** `DNA-utils-universal/ystr_predictor/models/deepy_v4_prod/`  
> **Last Updated:** 2026-03-10

---

## Overview

DeepY V4 — иерархический предсказатель Y-гаплогрупп по STR-маркерам. Обучает **дерево CatBoost-классификаторов**, каждый из которых различает только прямых потомков одного узла филогенетического дерева.

### Ключевые изменения V3 → V4

| Аспект | V3 (XGBoost) | V4 (CatBoost) |
|--------|-------------|---------------|
| Missing values | `-1` sentinel (учит как фичу!) | Нативная обработка NaN |
| Малые выборки | Overfitting | Ordered Boosting |
| Дисбаланс классов | `scale_pos_weight` | `auto_class_weights='Balanced'` |
| Арбитраж | Нет | Modal Scout + Dynamic Threshold |
| GPU | Есть | Быстрее (OBDT) |

---

## Trainer (`trainer_v4.py`)

### Использование

```bash
# Полное обучение
python trainer_v4.py \
  --input data/training_data.parquet \
  --output models/deepy_v4_prod

# Только пересборка дерева (без переобучения моделей)
python trainer_v4.py \
  --input data/training_data.parquet \
  --output models/deepy_v4_prod \
  --rebuild-tree-only
```

### Режимы

| Режим | Описание |
|-------|---------|
| **Full Training** | Обучает CatBoost-классификатор на каждом узле дерева |
| **`--rebuild-tree-only`** | Пересоздаёт `tree_structure.json` с актуальными `samples_per_class` **без переобучения моделей**. Используй после добавления новых сэмплов, когда модели ещё актуальны, но нужны свежие счётчики для Modal Arbitration |

### Логика обучения

1. **Загрузка данных** — Parquet с колонками: `ancestry_chain`, marker columns
2. **Построение дерева** — для каждого узла X, если >1 child branch:
   - Создаёт датасет: сэмплы потомков X, label = непосредственный ребёнок
   - **Исключает** сэмплы, принадлежащие точно X (undifferentiated)
3. **CatBoost обучение:**
   - `iterations=500`, `depth=6`, `learning_rate=0.05`
   - `boosting_type='Ordered'` если n < 5000 (anti-overfitting)
   - `boosting_type='Plain'` если n ≥ 5000 (скорость)
   - `auto_class_weights='Balanced'`
   - `nan_mode='Min'` (нативная обработка)
4. **Сохранение:**
   - `tree_structure.json` — структура дерева + `samples_per_class`
   - `model_*.cbm` — CatBoost модели для каждого узла
   - `modals.json` — модальные гаплотипы (филогенетические)

### Выходные артефакты

```
models/deepy_v4_prod/
├── tree_structure.json    # Дерево: узлы, дети, samples_per_class
├── modals.json            # Модальные гаплотипы для ModalScout
├── model_Root.cbm         # CatBoost модель для Root
├── model_R.cbm            # CatBoost модель для R
├── model_R-M269.cbm       # CatBoost модель для R-M269
└── ...                    # ~200+ моделей
```

---

## Predictor (`predictor_v4.py`)

### Пороги

| Параметр | Значение | Назначение |
|----------|---------|-----------|
| `CONFIDENCE_THRESHOLD` | `0.01` | Останавливает только при near-zero confidence |
| `MIN_PATH_SCORE` | `0.0001` | Cumulative floor для глубоких цепочек |
| `MIN_SAMPLES_FOR_TRUST` | `3` | Порог доверия CatBoost vs Modal Scout |

> **Стратегия:** Максимально глубокий проход по дереву. Лучше дать глубокое предсказание с низкой уверенностью, чем остановиться рано.

### Pipeline

```
Input: STR markers (dict)
  │
  ▼
Stage 0: Modal Scout
  ├── Загрузка modals.json
  ├── Hamming distance ко всем модалям
  └── Top candidates (подсказка для арбитража)
  │
  ▼
Stage 1: CatBoost Router (Beam Search)
  ├── Начинаем с Root
  ├── Загружаем model_Root.cbm → predict_proba
  ├── Beam width (default=1, recommended=3)
  └── На каждом шаге: Modal Arbitration
       ├── CatBoost prediction ↔ Modal distance
       ├── Dynamic Threshold (1.2 stable / 1.1 sparse)
       └── Override если modal distance << catboost distance
  │
  ▼
Confidence Gate: stop если prob < 0.01
  │
  ▼
Cumulative Score Gate: stop если path_score < 0.0001
  │
  ▼
Output: prediction path [{node, confidence, arbitration_details}]
```

### API Response Format

```json
{
  "haplogroup": "R-M269",
  "confidence": 0.87,
  "path": [
    {
      "node": "Root",
      "predicted": "R",
      "confidence": 0.95,
      "arbitration": null
    },
    {
      "node": "R",
      "predicted": "R-M269",
      "confidence": 0.91,
      "arbitration": {
        "type": "modal_override",
        "modal_candidate": "R-M269",
        "modal_distance": 3,
        "catboost_distance": 7,
        "threshold": 1.2
      }
    }
  ]
}
```

---

## Связанная документация

- [MODAL-ARBITRATION.md](./MODAL-ARBITRATION.md) — Deep-dive в арбитраж
- [API-REFERENCE-V4.md](./API-REFERENCE-V4.md) — V4 API endpoints
- [DeepY_Analysis_Skew_and_Modals.md](./DeepY_Analysis_Skew_and_Modals.md) — Аналитика проблем V3→V4
- [GEMINI.md](../../GEMINI.md) — Операционный гайд (краткая секция DeepY)
