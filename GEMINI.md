# DNA-utils-universal Project Context

> **⚠️ ВАЖНО**: Всегда добавляй в этот файл ссылки на важные для текущей стадии проекта файлы. Это позволяет быстро восстановить контекст при продолжении работы.

> **🚨 КРИТИЧЕСКИ ВАЖНО — НЕ УБИВАТЬ PRODUCTION СЕРВИСЫ!**
> 
> **ЗАПРЕЩЕНО** использовать широкие pkill/kill команды:
> ```bash
> # ❌ НИКОГДА НЕ ДЕЛАЙ ТАК — убьёт ВСЕ node процессы включая production!
> pkill -f "node"
> pkill -f "next"
> pkill -f "server.js"
> fuser -k 3000/tcp
> ```
> 
> **ПРАВИЛЬНО** — убивать только конкретный сервис:
> ```bash
> # ✅ Для haplo (порт 9003)
> pm2 restart haplo
> # или найти конкретный PID
> lsof -i :9003  # найти PID
> kill <PID>
> 
> # ✅ Для str-matcher (порт 3000)  
> pm2 restart str-matcher
> ```
> 
> **Инцидент 2026-01-15**: Агент убил str-matcher командой `pkill -f "node.*server.js"` пытаясь перезапустить haplo.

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
| Component | Port | Location |
|-----------|------|----------|
| Frontend | 3000 | str-matcher/ |
| Backend | 3001 | backend/ |
| PostgreSQL | 5432 | profiles, markers |

## Key Source Files
- `str-matcher/src/components/str-matcher/BackendSearch.tsx` - main search UI
- `str-matcher/src/components/str-matcher/AdvancedMatchesTable.tsx` - results table
- `str-matcher/src/hooks/useSessionCache.ts` - session cache hook
- `backend/routes/profiles.js` - API endpoints

## Recent Changes (2026-01-14)

### API Authentication (Hybrid)
Коммит `a036c05` добавил глобальную авторизацию, что сломало фронтенд. Исправлено:

| Route | Auth | Protection |
|-------|------|------------|
| `/api/profiles/*` | ❌ | Rate limiting |
| `/api/haplogroups/*` | ❌ | Rate limiting |
| `/api/databases/*` | ❌ | Rate limiting |
| `/api/samples/*` | ✅ API Key | Write ops |
| `/api/admin/*` | ✅ Master Key | Admin |

**Файл:** `backend/server.js` — auth применяется селективно.

### Performance Optimizations (2026-01-13)
1. **Infinite Scroll** - 30 rows initial, +30 on scroll
2. **On-Demand Rarity** - button to calculate
3. **markerCount Filtering** - Y37 limits visible markers

### Session Cache
- `useSessionCache` hook, "Use Session" checkbox

## Known Issues
See [task.md](./task.md) for full list.

## PM2 Commands
```bash
pm2 list
pm2 logs str-matcher-app --lines 30
pm2 restart str-matcher-app
```

## Available Domains (Oracle VPS)
| Domain | Status | Service |
|--------|--------|---------|
| pystr.valalav.ru | ✅ Active | Main app |
| snp.valalav.ru | ✅ Active | Haplo API |
| haplo.valalav.ru | ⚠️ DNS only | - |
| ysnp.valalav.ru | ⚠️ DNS only | - |
