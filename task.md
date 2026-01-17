# STR-Matcher Performance & Features Task List

## Completed ✅

### Performance Optimization
- [x] Infinite scroll (30 rows initial, +30 on scroll)
- [x] On-demand rarity calculation (button instead of auto)
- [x] Table height increased to 72vh
- [x] markerCount prop added to AdvancedMatchesTable (Y37 filtering)

### Session Cache
- [x] useSessionCache hook implemented
- [x] "Use Session" checkbox in UI
- [x] Local GD-based search against cached matches (calculateLocalGD)

## In Progress 🔄

### Bug Fixes
- [ ] 400 errors on page load (empty markers sent) - low priority
- [ ] Sticky query row in table - complex, deferred

## Todo 📋

### Potential Improvements
- [ ] React-window virtualization for extreme performance
- [ ] Export to CSV with filtered markers only
- [ ] Save/load session cache to file

## Notes
- Build command: `npm run build && cp -r .next/static .next/standalone/.next/`
- Restart: `pm2 restart str-matcher-app`
- Logs: `pm2 logs str-matcher-app --lines 50`
