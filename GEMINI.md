# YSTR Matcher - VM 135 Operations Guide

> **Primary server:** `192.168.10.135` (Ubuntu 24.04.3 LTS)  
> **User:** `ystrvaer03`  
> **Status:** ? PRODUCTION (Jan 18, 2026)

## ??? Service Architecture

| Service | Port | Technology | Status |
|---------|------|------------|--------|
| **Frontend** | 3000 | Next.js 15.1.11 | ? Running |
| **Backend API** | 9004 | Express + PostgreSQL | ? Docker |
| **FTDNA Haplo** | 9003 | Node.js (Express) | ? Running |
| **PostgreSQL** | 5432 | Docker (postgres:15-alpine) | ? Healthy |
| **Redis** | 6379 | Docker (redis:7-alpine) | ? Healthy |

## ?? Project Paths

```
~/str-matcher/              # Next.js frontend
~/DNA-utils-universal/      # Docker Compose stack (backend, postgres, redis)
~/ftdna_haplo/              # Haplogroup path service
```

## ?? Quick Start Commands

### Check All Services Status
```bash
# Docker containers
sudo docker ps --format "table {{.Names}}\t{{.Status}}"

# Ports
ss -tlpn | grep -E "3000|9003|9004|5432|6379"

# Frontend dev server
ps aux | grep "next"
```

### Restart Services

#### Frontend (Next.js)
```bash
# Stop all Next.js
sudo pkill -9 -f next

# Start fresh (clears cache)
cd ~/str-matcher && rm -rf .next
nohup npm run dev -- -H 0.0.0.0 > /tmp/next.log 2>&1 &

# Monitor logs
tail -f /tmp/next.log
```

#### Backend (Docker)
```bash
cd ~/DNA-utils-universal
sudo docker compose restart backend
sudo docker logs ystr-backend --tail 20
```

#### FTDNA Haplo Service
```bash
# Stop
pkill -f "node server/server.js"

# Start
cd ~/ftdna_haplo
PORT=9003 nohup node server/server.js > /tmp/haplo.log 2>&1 &

# Monitor
tail -f /tmp/haplo.log
```

#### Full Docker Stack
```bash
cd ~/DNA-utils-universal
sudo docker compose down
sudo docker compose up -d
```

## ?? Configuration Files

### Frontend Environment (`~/str-matcher/.env.local`)
```bash
NEXT_PUBLIC_API_URL=/api
BACKEND_URL=http://localhost:9004
FTDNA_HAPLO_URL=http://localhost:9003
# API keys: see secure storage
```

### Docker Environment (`~/DNA-utils-universal/.env`)
```bash
CORS_ORIGIN=http://192.168.10.135:3000
```

### Middleware (`~/str-matcher/src/middleware.ts`)
- Proxies `/api/*` requests to backend (9004) or haplo (9003)
- Auto-detects haplogroup requests via path patterns
- Adds API key for authenticated endpoints

## ?? Common Issues & Fixes

### 1. 500 Error on API Calls

**Check 1: Backend running?**
```bash
curl -s http://localhost:9004/health
# Expected: {"status":"ok"}
```

**Check 2: CORS configured?**
```bash
sudo docker exec ystr-backend printenv | grep CORS
# Expected: CORS_ORIGIN=http://192.168.10.135:3000
```

**Fix CORS:**
```bash
echo "CORS_ORIGIN=http://192.168.10.135:3000" > ~/DNA-utils-universal/.env
cd ~/DNA-utils-universal && sudo docker compose up -d backend
```

### 2. 429 Too Many Requests

Rate limit: 100 requests per 15 minutes.

**Fix: Restart Redis to clear counters**
```bash
sudo docker restart ystr-redis ystr-backend
```

### 3. Database Function Missing

If logs show `function find_matches_strict does not exist`:

```bash
# Load migrations
cat ~/DNA-utils-universal/database/migrations/012_haplo_prefilter.sql | \
  sudo docker exec -i ystr-postgres psql -U postgres -d ystr_matcher
```

### 4. Haplogroup Path 500 Error

**Check if service running:**
```bash
ss -tlpn | grep 9003
```

**Start if missing:**
```bash
cd ~/ftdna_haplo
PORT=9003 nohup node server/server.js > /tmp/haplo.log 2>&1 &
```

### 5. Port Already In Use

```bash
# Find process using port
sudo lsof -i :3000
# or
ss -tlpn | grep 3000

# Kill it
sudo kill -9 <PID>
```

## ??? Database Operations

### Connect to PostgreSQL
```bash
sudo docker exec -it ystr-postgres psql -U postgres -d ystr_matcher
```

### Common Queries
```sql
-- Count profiles
SELECT count(*) FROM ystr_profiles;

-- Check functions exist
\df find_matches*

-- Database size
SELECT pg_size_pretty(pg_database_size('ystr_matcher'));
```

### Create profiles view (if missing)
```sql
CREATE VIEW profiles AS SELECT * FROM ystr_profiles;
```

## ?? Database Statistics (Jan 18, 2026)

- **Total Profiles:** 318,773
- **Unique Haplogroups:** ~42,887
- **Database Size:** ~1.5 GB
- **Top Haplogroups:** R-M269 (34.6%), I-M253 (7.7%), E-M35 (3.5%)

## ??? Security Notes

1. **LXC 109 (192.168.10.170):** ?? COMPROMISED - Do not use directly
2. **Proxmox Host (192.168.10.139):** Use for container management only
3. **Malware removed:** `process.js` backdoor (connects to 213.35.105.96)
4. **All services localhost-bound:** External access only via Next.js proxy

## ?? Maintenance Tasks

### Weekly
- Check Docker container health
- Review logs for errors
- Monitor disk space (`df -h`)

### After Server Restart
```bash
# Start Docker stack
cd ~/DNA-utils-universal && sudo docker compose up -d

# Wait for healthy containers
sleep 10

# Start frontend
cd ~/str-matcher
nohup npm run dev -- -H 0.0.0.0 > /tmp/next.log 2>&1 &

# Start haplo service
cd ~/ftdna_haplo
PORT=9003 nohup node server/server.js > /tmp/haplo.log 2>&1 &
```

### Backup Commands
```bash
# Backup PostgreSQL
sudo docker exec ystr-postgres pg_dump -U postgres ystr_matcher | gzip > backup_$(date +%Y%m%d).sql.gz

# Backup project files
tar -czf str-matcher-backup.tar.gz ~/str-matcher ~/ftdna_haplo
```

## ?? Access Information

- **Web UI:** http://192.168.10.135:3000
- **Backend Search:** http://192.168.10.135:3000/backend-search
- **SSH:** See secure credential storage

---
*Last updated: Jan 18, 2026*

---

## ?? Запу на новом сервере (после клонирования VM)

.Xauthority .bash_history .bash_logout .bashrc .cache .config .npm .pm2 .profile .ssh .sudo_as_admin_successful CHANGELOG.md CLAUDE.md DNA-utils-universal GEMINI.md critical-test.js database ecosystem.config.js export_final_clean.json export_final_v4.json export_final_verified.json ftdna_haplo load-test-extended.js load-test.js match_profile.txt package.json problem.md search_response.json str-matcher tatus venv  запускаются:---### А
- ? Docker daemon (все к---)
- ? PM2 (str-matcher, ftdna-haplo)

### Требуется настроить вручную:

#### 1. Изменить IP в CORS (ОБЯЗАТЕЛЬНО!)
```bash
# Узнать новый IP
ip addr show | grep "inet " | grep -v 127.0.0.1

#  новый IP в CORS
echo "CORS_ORIGIN=http://<NEW_IP>:3000" > ~/DNA-utils-universal/.env

# Пер backend
cd ~/DNA-utils-universal && sudo docker compose restart backend
```

#### 2 что всё работает. Пров
```bash
# PM2 статус
pm2 list

# Docker статус
sudo docker ps

# Health checks
curl http://localhost:3000           # Frontend
curl http://localhost:9003/health    # Haplo service
curl http://localhost:9004/health    # Backend API
```

#### 3. Если PM2 не стартовал автоматичес
```bash
pm2 resurrect
# или
pm2 start ~/ecosystem.config.js
pm2 save
```

### Быстрый чеклист пос клонирования:
```bash
# === ВЫПОЛНИТЬ СРАЗУ ПОС КЛОНИРОВАНИЯ ===

# 1. Получить новый IP
NEW_IP=$(hostname -I | awk '{print $1}')
echo "New IP: $NEW_IP"

# 2. Обновить CORS
echo "CORS_ORIGIN=http://${NEW_IP}:3000" > ~/DNA-utils-universal/.env

# 3. Перезапустить backend
cd ~/DNA-utils-universal && sudo docker compose restart backend

# 4 сервисы. Пров
pm2 list
sudo docker ps --format "table {{.Names}}\t{{.Status}}"

# 5. Тест API
curl -s http://localhost:3000/api/profiles/stats/database | head -c 100

echo "? Готово! Открой http://${NEW_IP}:3000"
```

### Возможные проблемы:

| Пробл | Решение |
|----------|---------|
| 500 CORS error | Обновить CORS_ORIGIN в .env |
| PM2 processes stopped | `pm2 resurrect` или `pm2 start ~/ecosystem.config.js` |
| Docker not running | `sudo systemctl start docker` |
| Port conflict | `sudo l `kill PID` |

---

## ?? Clone-Ready Architecture (Jan 18, 2026)

### Что было сделано:
1. **Dynamic CORS** - backend автоматиче разрешает все IP из локальной сети (192.168.*.*, 10.*.*.*, 172.16-31.*.*)
2. **Setup Script** - `/usr/local/bin/ystr-setup` для автоконфигурации п--- клонирования
3. **PM2 Autostart** - все Node.js сервисы стартуют автоматически

### После клони--- VM:
```bash
# Опционально - можно просто з VM и всё должно работать!
# Если нужна яв конфигурация:
ystr-setup
```

### Как работает Dynamic CORS:
```javascript
// server. разрешает:js - автома
// 1. Запросы без origin (curl, server-to-server)
// 2. localhost:* (development)
// 3. 192.168.*.* (домашняя сеть)
// 4. 10.*.*.* (корпоративная сеть)
// 5. 172.16-31.*.* (Docker networks)
// 6. Явный CORS_ORIGIN из .env (для production домена)
```

### Проверка после клонировани:
```bash
# Сервисы
pm2 list
sudo docker ps

# Health
curl http://localhost:9004/health
curl http://localhost:3000
```
