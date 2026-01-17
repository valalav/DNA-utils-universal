---
description: Safe UI component development protocol - MANDATORY CHECKLIST
---

# Safe UI Development Protocol

> [!CAUTION]
> **DO NOT SAY "ГОТОВО" OR "ИСПРАВЛЕНО" UNTIL ALL CHECKS PASS**

## BEFORE ANY CODE CHANGE

- [ ] **1. Git commit current state**
  ```bash
  git add -A && git commit -m "checkpoint: before [change description]"
  ```

- [ ] **2. Note the current BUILD_ID**
  ```bash
  cat str-matcher/.next/BUILD_ID
  ```

## MAKING CHANGES

- [ ] **3. Make ONE change at a time** — never multiple unrelated changes

- [ ] **4. Build and check for errors**
  ```bash
  cd str-matcher && npm run build 2>&1 | tail -30
  ```

- [ ] **5. Verify BUILD_ID changed** (proves new build succeeded)
  ```bash
  cat str-matcher/.next/BUILD_ID  # must be different from step 2
  ```

## AFTER BUILD

- [ ] **6. Restart PM2**
  ```bash
  pm2 restart str-matcher-app
  ```

- [ ] **7. Wait and verify HTTP 200**
  ```bash
  sleep 5 && curl -s -o /dev/null -w "%{http_code}" http://localhost:3000/backend-search
  # MUST return 200, not 000 or 500
  ```

- [ ] **8. Check PM2 logs for errors**
  ```bash
  pm2 logs str-matcher-app --lines 5 --nostream 2>&1 | grep -i error
  # MUST show "NO ERRORS" or only old errors
  ```

## ONLY AFTER ALL CHECKS PASS

- [ ] **9. VISUAL CHECK — open browser and verify layout**
  - Take screenshot or use browser_subagent to verify:
    - Buttons are grouped together (not scattered)
    - No overlapping elements  
    - Text is readable, not cut off
    - Responsive behavior works on different widths
  - **IF LAYOUT IS BROKEN — FIX BEFORE REPORTING SUCCESS**

- [ ] **10. Git commit the working change**
  ```bash
  git add -A && git commit -m "feat: [description of what works]"
  ```

- [ ] **11. THEN report success to user**

---

## WHEN USER REPORTS PROBLEM

1. **ASK** what exactly is broken before any action
2. **CHECK** `pm2 logs` and `curl` status first
3. **FIX** the specific issue, don't blindly rollback
4. **VERIFY** fix worked before reporting

---

## FORBIDDEN ACTIONS

❌ Saying "готово" before HTTP 200 verified  
❌ Making multiple changes without intermediate commits  
❌ Using `git checkout` without understanding what it affects  
❌ Skipping build verification steps  
