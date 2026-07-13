# Frontend Components — Prediction UI

> **Framework:** Next.js 15 + React 18  
> **Path:** `str-matcher/src/components/str-matcher/`  
> **Last Updated:** 2026-03-10

---

## Компоненты

### PredictHaplogroup.tsx

**Назначение:** Кнопка запуска предсказания DeepY V4 + отображение результата.

**Props:**

```typescript
interface PredictHaplogroupProps {
  markers: Record<string, string>;      // STR-маркеры для предсказания
  onPrediction?: (result: any) => void; // Callback с результатом
}
```

**Поведение:**
1. Рендерит кнопку «Predict Haplogroup (DeepY V4 + Arbitration)»
2. По клику вызывает `usePredictHaplogroup` hook
3. Показывает результат: гаплогруппу, confidence, метод
4. Рендерит `PredictionExplainer` для визуализации пути

**Расположение в UI:** Внутри `SearchSettings` секции в `STRMatcher` и `BackendSearch`, появляется когда введены маркеры.

---

### PredictionExplainer.tsx

**Назначение:** Визуализация пути предсказания — пошаговый drill-down по филогенетическому дереву.

**Props:**

```typescript
interface PredictionExplainerProps {
  path: PredictionStep[];  // Массив шагов предсказания
}

interface PredictionStep {
  node: string;           // Текущий узел ("Root", "R", "R-M269")
  predicted: string;      // Предсказанный ребёнок
  confidence: number;     // Вероятность (0-1)
  candidates: string[];   // Все кандидаты
  probabilities: number[];// Вероятности кандидатов
  arbitration?: {
    type: 'confirmed' | 'modal_override' | 'no_modal';
    modal_candidate: string;
    modal_distance: number;
    catboost_distance: number;
    threshold: number;
  };
}
```

**Визуальные элементы:**
- **Confidence bar** — горизонтальная полоса уверенности (зелёный/жёлтый/красный)
- **Branch probabilities** — распределение вероятностей по кандидатам
- **Arbitration badge:**
  - ✅ `confirmed` — CatBoost и Modal согласны
  - ⚠️🧪 `modal_override` — Modal Scout переопределил CatBoost (жёлтый badge)
  - ❓ `no_modal` — Нет модальных данных
- **Cumulative score** — произведение вероятностей по всему пути

---

### usePredictHaplogroup.ts

**Назначение:** React hook для вызова Prediction API.

```typescript
function usePredictHaplogroup() {
  const predict: (markers: Record<string, string>) => Promise<void>;
  const loading: boolean;
  const result: PredictionResult | null;
  const error: string | null;
}
```

**Как работает:**
1. Нормализует маркеры (trim, lowercase keys)
2. `POST /api/haplogroups/predict` с `method: 'python_v3'`
3. Next.js middleware проксирует на `http://backend:9004/api/predict/v3`
4. Возвращает полный результат включая `path` для `PredictionExplainer`

---

## Интеграция в основной UI

### STRMatcher.tsx (Client-side search)

```tsx
{/* DeepY AI Predictor — появляется когда есть маркеры */}
{query && Object.keys(query.markers).length > 0 && (
  <PredictHaplogroup
    markers={query.markers}
    onPrediction={(result) => console.log('AI Prediction:', result)}
  />
)}
```

### BackendSearch.tsx (Server-side search)

Аналогичная интеграция — `PredictHaplogroup` рендерится в секции настроек поиска.

---

## Два режима поиска

| Компонент | Источник данных | Поиск | DeepY |
|-----------|----------------|-------|-------|
| `STRMatcher` | CSV файлы (client-side) | In-memory array | ✅ |
| `BackendSearch` | PostgreSQL (server-side, 318K profiles) | SQL + API | ✅ |

Оба компонента используют одинаковый `PredictHaplogroup` для предсказания.

---

## Связанная документация

- [API-REFERENCE-V4.md](./API-REFERENCE-V4.md) — API endpoints
- [DEEPY-V4-ARCHITECTURE.md](./DEEPY-V4-ARCHITECTURE.md) — Архитектура V4
- [COLOR-CODING-GUIDE.md](./COLOR-CODING-GUIDE.md) — UI цветовая схема
