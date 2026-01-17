# DNA-utils-universal Project Context

> **⚠️ ВАЖНО**: Всегда добавляй в этот файл ссылки на важные для текущей стадии проекта файлы. Это позволяет быстро восстановить контекст при продолжении работы.

## Related Files
- **Task List**: [task.md](./task.md) - current progress and todos
- **Frontend**: [str-matcher/](./str-matcher/) - Next.js app
- **Backend**: [backend/](./backend/) - Express.js API

## Quick Start
```bash
cd ~/DNA-utils-universal/str-matcher
npm run build
cp -r .next/static .next/standalone/.next/
pm2 restart str-matcher-app
```

## Architecture
| Component | Port | Location | Managed By |
|-----------|------|----------|------------|
| Frontend | 3000 | str-matcher/ | PM2 (str-matcher-app) |
| Backend | 9005 | backend/ | PM2 (backend) |
| Haplo API | 9003 | ftdna_haplo/ | PM2 (ftdna-haplo-app) |
| PostgreSQL | 5432 | - | systemd |

## ⚠️ КРИТИЧНО: Systemd vs PM2

**Backend должен работать ТОЛЬКО через PM2, НЕ через systemd!**

Существуют старые systemd сервисы которые **ОТКЛЮЧЕНЫ** (и должны оставаться отключёнными):
- `ystr-backend.service` - ❌ ОТКЛЮЧЁН (запускал старый код от root)
- `str-matcher.service` - ❌ ОТКЛЮЧЁН
- `ftdna-haplo.service` - ❌ ОТКЛЮЧЁН

**Если сервис не работает** - первым делом проверь:
```bash
# Кто слушает на порту?
ss -tlnp | grep 9005

# Есть ли процесс от root?
ps aux | grep "node.*server" | grep root

# Если есть root процесс - это systemd сервис, убей его:
sudo systemctl stop ystr-backend.service
sudo systemctl disable ystr-backend.service
pm2 restart backend
```

**Инцидент 2026-01-16**: Backend не находил совпадения потому что systemd сервис `ystr-backend.service` запускал старую версию кода от root на порту 9005, а PM2 backend не мог запуститься.

## Key Source Files
- `str-matcher/src/components/str-matcher/BackendSearch.tsx` - main search UI
- `str-matcher/src/components/str-matcher/AdvancedMatchesTable.tsx` - results table
- `str-matcher/src/hooks/useSessionCache.ts` - session cache hook
- `backend/routes/profiles.js` - API endpoints

## Recent Changes (2026-01-13)

### Performance Optimizations
1. **Infinite Scroll** - 30 rows initial, +30 on scroll
2. **On-Demand Rarity** - button to calculate, disabled by default
3. **markerCount Filtering** - Y37 properly limits visible markers

### Session Cache
- `useSessionCache` hook, "Use Session" checkbox, local filtering

## Known Issues
See [task.md](./task.md) for full list.

## PM2 Commands
```bash
pm2 list
pm2 logs str-matcher-app --lines 30
pm2 restart str-matcher-app
```

## Debugging Rules
- **НИКОГДА** не предлагай "очистить кэш браузера", "открыть в новом окне", "hard refresh" - пользователь всегда это делает
- Исключай простые решения сразу, ищи реальную причину
- Нужны 100% доказательства перед выводами - проверяй логи, код, делай тестовые запросы
- **При проблемах с backend** - ПЕРВЫМ ДЕЛОМ проверь нет ли процесса от root (`ps aux | grep root | grep node`). Если есть - это systemd сервис со старым кодом!
