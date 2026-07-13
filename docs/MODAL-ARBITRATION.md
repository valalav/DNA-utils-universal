# Modal Arbitration

> **Компонент:** `ModalScout` в `predictor_v4.py`  
> **Данные:** `models/deepy_v4_prod/modals.json`  
> **Last Updated:** 2026-03-10

---

## Зачем нужен арбитраж

CatBoost **ненадёжен** в двух ситуациях:

1. **Малые выборки** (< 3 сэмпла в классе) — модель не обучена на достаточных данных
2. **Смежные клады** — похожие STR-паттерны, разные SNP-ветки

Modal Arbitration использует **филогенетическое расстояние до модальных гаплотипов** как независимый сигнал для проверки и корректировки CatBoost.

---

## Архитектура

### ModalScout

```python
class ModalScout:
    def __init__(self, modals_path: str):
        self.modals = load_json(modals_path)  # modals.json
    
    def find_top_candidates(self, markers: dict, top_n=10) -> list:
        """Ранжирует ВСЕ модальные гаплотипы по Hamming distance"""
        
    def arbitrate(self, catboost_pred, catboost_prob, markers, node, tree_info) -> ArbitrationResult:
        """Арбитраж между CatBoost и Modal на каждом шаге"""
```

### modals.json

Формат модальных данных:

```json
{
  "R-M269": {
    "markers": {"DYS393": "13", "DYS390": "24", ...},
    "sample_count": 1523
  },
  "I-M253": {
    "markers": {"DYS393": "13", "DYS390": "23", ...},
    "sample_count": 847
  }
}
```

Модали генерируются скриптом `generate_phylogenetic_modals.py` на основе медиан по каждому маркеру внутри клады.

---

## Логика арбитража

### Вызов

На **каждом шаге** beam search, после CatBoost prediction:

```
CatBoost → predicted="R-M269", prob=0.65
ModalScout → modal distance to "R-M269" = 5, to "R-L21" = 2
```

### Dynamic Threshold

| Тип клады | samples_per_class | Threshold |
|-----------|------------------|-----------|
| Стабильная (верхняя) | > 100 | `1.2` |
| Разреженная (терминальная) | ≤ 100 | `1.1` |

### Формула override

```python
ratio = catboost_modal_dist / alternative_modal_dist

if ratio > dynamic_threshold:
    # CatBoost overridden → используем Modal candidate
    result = alternative_candidate
else:
    # CatBoost подтверждён
    result = catboost_prediction
```

**Пример:**
- CatBoost предсказал `R-M269`, modal dist до `R-M269` = 7
- Modal dist до `R-L21` = 3
- ratio = 7 / 3 = 2.33 > 1.2 → **Override: R-L21**

---

## Три сценария

### 1. Слабый CatBoost класс

CatBoost уверен в классе, но modal distance показывает другой кандидат намного ближе.

```
CatBoost: R-M269 (prob=0.72)
Modal distances: R-M269=8, R-L21=2
Ratio: 8/2 = 4.0 > 1.2 → OVERRIDE → R-L21
```

**Причина:** CatBoost обучен на смещённой выборке, где R-M269 доминирует.

### 2. Редкий класс пропущен

CatBoost не видел достаточно сэмплов редкого класса и предсказывает частый.

```
CatBoost: J-M172 (prob=0.55)
Modal distances: J-M172=6, J-P58=1
Ratio: 6/1 = 6.0 > 1.1 → OVERRIDE → J-P58
```

**Причина:** J-P58 имеет < 3 сэмпла в обучении, но модаль точно совпадает.

### 3. Оба класса хорошо представлены

CatBoost и Modal согласны или ratio ниже порога.

```
CatBoost: E-M35 (prob=0.83)
Modal distances: E-M35=2, E-V13=4
Ratio: 2/4 = 0.5 < 1.2 → CONFIRMED → E-M35
```

---

## MIN_SAMPLES_FOR_TRUST

```python
MIN_SAMPLES_FOR_TRUST = 3
```

Если `samples_per_class` для предсказанного CatBoost класса < 3:
- Автоматически вес Modal Scout **увеличивается**
- Порог override снижается (более агрессивный арбитраж)

---

## Как обновить модали

```bash
# 1. Пересобрать tree_structure.json с актуальными counts
python trainer_v4.py --input data.parquet --output models/deepy_v4_prod --rebuild-tree-only

# 2. Перегенерировать модали
python generate_phylogenetic_modals.py \
  --input data.parquet \
  --tree models/deepy_v4_prod/tree_structure.json \
  --output models/deepy_v4_prod/modals.json
```

---

## Связанная документация

- [DEEPY-V4-ARCHITECTURE.md](./DEEPY-V4-ARCHITECTURE.md) — Полная архитектура V4
- [DeepY_Analysis_Skew_and_Modals.md](./DeepY_Analysis_Skew_and_Modals.md) — Исследование проблемы skew и модалей
