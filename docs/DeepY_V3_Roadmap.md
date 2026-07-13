# DeepY V3: Recursive Hierarchical Predictor Implementation Plan

## 1. Executive Summary

**Problem:** The previous V2 architecture ("Backbone + Experts") uses flat classification within major clades. This fails for deep lineages (e.g., 20+ levels deep like `J-Y94477`) because of extreme class imbalance. A flat model sees 10,000 samples of `J-M172` and only 3 of `J-Y94477`, inevitably biasing towards the broad label.

**Solution:** **DeepY V3** creates a dynamic **Tree of Classifiers**. Instead of one large model, we train hundreds of small "Node Classifiers". Each classifier has a simple job: "I am at Node X. Which of my *direct* children does this sample belong to?".

**Outcome:**

* **Precision:** Rare deep subclades compete only with their siblings, not with the entire database.
* **Scalability:** The model automatically scales to any depth (5, 20, or 50 levels) as long as data exists.
* **Explainability:** We can trace exactly where a prediction loses confidence in the chain.

---

## 2. Technical Architecture

### Component 1: Data Curation (The Foundation)

**Goal:** Provide the "Map" for the territory.
**Changes:**

1. **Ancestry Chain:** Every sample must carry its phylogenetic path.
    * *Input:* `Kit 55520`, Label: `J-Y94477`
    * *Output:* `chain: ['J', 'J-M172', 'J-M410', 'J-L26', ..., 'J-Y94477']`
2. **YFull Priority:** Enforce YFull naming conventions to ensure the tree is consistent (ftdna sometimes skips levels or uses aliases).

### Component 2: Recursive Trainer (`trainer_v3.py`)

**Goal:** Build the "Checkpoints".
**Logic:**
Instead of loops, we use recursion.

* **Function:** `train_node(current_node_name, available_samples)`
* **Step 1:** Filter `available_samples` to find those that belong to `current_node_name`'s children.
* **Step 2:** If >1 children branches have data:
  * Train `XGBClassifier` to distinguish *only* these children.
  * Save `model_{safe_name}.joblib`.
* **Step 3:** For each child, recurse: `train_node(child_name, child_samples)`.

**Critical Rule:** Samples that stop *at* the current node (undifferentiated) are **excluded** from training the step down. We only teach the model to distinguish divergent paths.

### Component 3: Recursive Predictor (`predictor_v3.py`)

**Goal:** The "Navigator".
**Logic:**

1. Start at `ROOT` (or Major Clade).
2. **Loop:**
    * Load model for `CurrentNode`.
    * Predict `NextNode`.
    * Check Confidence.
    * If Confidence > Threshold: `CurrentNode = NextNode`.
    * Else: Stop.

---

## 3. Implementation Steps

### Phase 6.1: Data Curation Refinement

- [x] **Add Ancestry Chain:** Modified `data_curator.py` to extract `path` from Haplo API and save it as `ancestry_chain` list in parquet.
* [ ] **Verify YFull Sync:** Ensure `resolve_haplogroups` correctly prioritizing YFull paths to avoid "broken chains".

### Phase 6.2: The Recursive Trainer

- [ ] **Create `trainer_v3.py`:**
  * [ ] `build_tree_index(df)`: Helper to map every node name to its children and relevant sample IDs.
  * [ ] `train_recursive()`: The core logic described above.
  * [ ] **Parallelization:** Training hundreds of small models can be slow. Use `joblib` or simply sequential execution (since models are tiny).
  * [ ] **Persistence:** Save not just models, but `tree_structure.json` to know valid paths without loading models.

### Phase 6.3: The Recursive Predictor

- [ ] **Create `predictor_v3.py`:**
  * [ ] Load `tree_structure.json`.
  * [ ] Implement `predict_deep(markers)` function.
  * [ ] Support "Beam Search" (optional): If confidence is split (49% vs 51%), explore both branches? *Start with greedy approach first.*

### Phase 6.4: Verification

- [ ] **Golden Case (Pizhinov):**
  * [ ] Run prediction for Kit 55520.
  * [ ] **Expectation:** Path should go deeper than `J-M172`. Even if it stops before `Y94477` due to data, it should reach `J-L26` or `J-M410`.
  * [ ] **Drill-down Check:** Verify the logs show specific decisions at each node.

---

## 4. Why this is better than V2 (Comparison)

| Feature | V2 (Flat Experts) | V3 (Recursive Tree) |
| :--- | :--- | :--- |
| **Hierarchy** | 2 Levels (Backbone -> Expert) | N Levels (Unlimited) |
| **Class Imbalance** | Severe (10k vs 5 samples) | **Solved** (Local comparisons only) |
| **Deep Lineages** | Ignored (biased to ancestor) | **Detected** (if reachable step-by-step) |
| **Maintenance** | Hard (retrain huge experts) | Easy (retrain specific sub-branches) |
