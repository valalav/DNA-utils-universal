# 🛡️ Logic: Marker Panel Filtering (80% Rule)

*Core Algorithm for Match Quality Assurance*

## 🎯 The Purpose

To prevent "false positives" where a profile with very few markers (e.g., 12) artificially scores a 100% match against a high-resolution query (e.g., 111 markers), the system enforcing a **Minimum Marker Threshold**.

## 📏 The 80% Rule

For a profile to be considered a valid match, it must possess **at least 80%** of the markers required by the selected panel.

> **Formula:** `MinRequired = CEIL(SelectedPanelSize * 0.8)`

### Thresholds Table

| Panel | Markers | Min Required (80%) |
|:---|:---:|:---:|
| **Y-STR12** | 12 | **10** |
| **Y-STR37** | 37 | **30** |
| **Y-STR67** | 67 | **54** |
| **Y-STR111** | 111 | **89** |

---

## 💻 Implementation: Client-Side (Standard Search)

The primary search runs effectively in the browser (frontend).

**File:** `str-matcher/src/utils/calculations.ts`
**Function:** `calculateGeneticDistance`

```typescript
// 1. Determine active markers for the selected panel (e.g., Y-STR37)
const markersToCompare = markerGroups[selectedMarkerCount];

// 2. Count how many of these markers the QUERY actually has data for
const activeMarkers = markersToCompare.filter(marker => 
  marker in profile1 && profile1[marker]?.trim()
);

// 3. Calculate the dynamic threshold
const minRequired = Math.ceil(activeMarkers.length * 0.8);

// 4. Compare with the MATCH profile
// ... counting compared markers ...

// 5. Hard stop if threshold not met
if (comparedCount < minRequired) {
  return {
    distance: 0,
    comparedMarkers: comparedCount,
    percentIdentical: 0,
    hasAllRequiredMarkers: false // Excludes from results
  };
}
```

---

## ☁️ Implementation: Server-Side (Backend Search)

The backend search (PostgreSQL) does **NOT** enforce the 80% rule at the SQL level.

**SQL Function:** `find_matches_strict`

- Uses `p.markers ?& q.keys` — checks that candidate profile contains all **query** marker keys
- Does **NOT** enforce minimum marker count based on panel size

**Frontend Post-Processing:** `str-matcher/src/components/str-matcher/BackendSearch.tsx`

- After receiving results from SQL, filters by **dynamic** threshold: `Math.ceil(actualQueryMarkers * 0.8)`
- Applied in: `handleSearchByKit`, `handleKitNumberClick`, `mergeProfiles`

```typescript
// Dynamic threshold based on ACTUAL query markers (not panel size!)
const actualQueryMarkers = Object.keys(filteredMarkers).length;
const minRequired = Math.ceil(actualQueryMarkers * 0.8);

// Applied after backend returns results:
const cleanedMatches = searchMatches.filter(match =>
  match.comparedMarkers >= minRequired
);
```

> **Why dynamic?** Non-FTDNA labs may return only 20 of 37 Y37 markers.
> With a fixed threshold (30), ALL results would be filtered out.
> Dynamic: `ceil(20 * 0.8) = 16` — correct minimum for the actual data.

---

## 🔄 Implementation: Web Workers (Local Search)

**Files:**

- `str-matcher/src/workers/matchWorker.ts` — `quickFilter` function
- `str-matcher/src/workers/comparison.worker.ts` — `minRequired` map

Both workers enforce the same thresholds (10/30/54/89) in their pre-filtering stage.

> ⚠️ Workers still use hardcoded panel-based thresholds. For non-standard panels,
> use Backend Search (which has the dynamic threshold).

---

## 📥 Implementation: Imported Profiles

**File:** `BackendSearch.tsx` → `mergeProfiles` function

Imported profiles (via CSV/FTDNA import) are filtered by the same 80% threshold before merging into results. Profiles with fewer markers than `MIN_REQUIRED_MARKERS[panel]` are excluded.

---

## 🔍 Validation Example

**Scenario:**

- **Query:** Full 37 marker kit.
- **Database:** Contains "Partial Kit A" (10 markers).
- **Action:** User searches with "Panel: 37".

**Outcome:**

1. **Threshold:** 37 * 0.8 = **30 markers**.
2. **Check:** Kit A has 10 markers.
3. **Result:** 10 < 30. Kit A is **EXCLUDED** from results.
    - *Effect:* Prevents Kit A from showing up as a "Top Match" with 0 GD but low confidence.

**Correction:**

- To see "Partial Kit A", the user must switch the search panel to **Y-STR12**.
- **Threshold:** 12 * 0.8 = **10 markers**.
- **Result:** 10 >= 10. Kit A is **INCLUDED**.

## ✅ Status

- **Client-Side (`calculations.ts`):** ✅ Dynamic 80% rule.

- **Workers (`matchWorker.ts`, `comparison.worker.ts`):** ✅ Fixed Feb 9, 2026 — thresholds aligned to 80%.
- **Backend Search (`BackendSearch.tsx`):** ✅ Fixed Feb 9, 2026 — post-filtering added.
- **Imported Profiles (`mergeProfiles`):** ✅ Fixed Feb 9, 2026 — 80% filter applied.
- **SQL (`find_matches_strict`):** ⚠️ No panel-based filtering (only key presence check).

**Last Updated:** 2026-02-09
