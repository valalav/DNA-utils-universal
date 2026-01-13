# Post-Mortem: 2026-01-13 - Netbird Binary Corruption & Haplogroup API 404

## Incident Summary
Domain pystr.valalav.ru was unreachable (504 Gateway Timeout) and Haplogroup API returned 404.

## Root Causes
1. **Netbird Binary Corruption**: Auto-update created 0-byte binary.
2. **Api Routing**: Middleware sent valid requests to wrong port.
3. **Zombie Process**: Port 9003 held by dead process.

## Resolution
- Reinstalled Netbird
- Fixed middleware.ts routing
- Killed zombie process

## Prevention
- **Action**: `sudo apt-mark hold netbird` (Implemented)
