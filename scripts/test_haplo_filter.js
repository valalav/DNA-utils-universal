/**
 * Тест: Фильтрация по major haplogroup для ускорения БЕЗ потери точности
 * 
 * Идея: Если query profile имеет haplogroup, можно сначала искать только среди
 * той же major haplogroup (первая буква: R, I, E, J, G, etc.)
 * 
 * Критерий успеха: 
 * - Speedup > 10x
 * - Потеря результатов = 0% (все топ-100 совпадений должны быть найдены)
 */
const { Pool } = require('pg');

const pool = new Pool({
    host: 'localhost', port: 5432,
    database: 'ystr_matcher', user: 'postgres', password: 'postgres'
});

async function testHaplogroupFiltering() {
    console.log('🧬 Тест: Major Haplogroup Pre-filtering\n');
    console.log('='.repeat(60));

    // 1. Получаем профиль с известной haplogroup
    const profileRes = await pool.query(`
    SELECT kit_number, markers, haplogroup 
    FROM ystr_profiles 
    WHERE markers IS NOT NULL 
      AND haplogroup IS NOT NULL 
      AND haplogroup != ''
      AND LENGTH(haplogroup) > 0
    ORDER BY RANDOM() 
    LIMIT 1
  `);

    const query = profileRes.rows[0];
    const majorHaplo = query.haplogroup.charAt(0).toUpperCase();

    console.log('Query kit:', query.kit_number);
    console.log('Haplogroup:', query.haplogroup);
    console.log('Major haplogroup:', majorHaplo);
    console.log('Markers count:', Object.keys(query.markers).length);

    const maxDistance = 10;
    const queryJson = JSON.stringify(query.markers);

    // 2. Статистика по haplogroups
    const statsRes = await pool.query(`
    SELECT 
      COUNT(*) as total,
      COUNT(*) FILTER (WHERE LEFT(UPPER(haplogroup), 1) = $1) as same_haplo,
      COUNT(*) FILTER (WHERE haplogroup IS NULL OR haplogroup = '') as no_haplo
    FROM ystr_profiles
  `, [majorHaplo]);

    const stats = statsRes.rows[0];
    console.log('\n📊 Статистика базы:');
    console.log('   Всего профилей:', stats.total);
    console.log('   С haplogroup', majorHaplo + '*:', stats.same_haplo,
        `(${(stats.same_haplo / stats.total * 100).toFixed(1)}%)`);
    console.log('   Без haplogroup:', stats.no_haplo);

    // 3. BASELINE: Полный поиск без фильтра по haplogroup
    console.log('\n--- BASELINE (без фильтра по Hg) ---');
    let start = Date.now();

    const baselineRes = await pool.query(`
    SELECT kit_number, haplogroup,
           public.calculate_genetic_distance($1::jsonb, markers, 37) as gd
    FROM ystr_profiles
    WHERE marker_signature && public.generate_marker_signature($1::jsonb)
      AND markers ?& (SELECT ARRAY_AGG(key) FROM jsonb_object_keys($1::jsonb) key)
      AND public.calculate_genetic_distance($1::jsonb, markers, 37) <= $2
    ORDER BY gd ASC
    LIMIT 100
  `, [queryJson, maxDistance]);

    const baselineTime = Date.now() - start;
    console.log('Time:', baselineTime, 'ms');
    console.log('Matches:', baselineRes.rows.length);

    // Анализ haplogroups в результатах baseline
    const baselineHaplos = {};
    for (const r of baselineRes.rows) {
        const hg = r.haplogroup ? r.haplogroup.charAt(0).toUpperCase() : 'UNKNOWN';
        baselineHaplos[hg] = (baselineHaplos[hg] || 0) + 1;
    }
    console.log('Haplogroups в результатах:', baselineHaplos);

    // 4. OPTIMIZED: Поиск только среди той же major haplogroup
    console.log('\n--- OPTIMIZED (только Hg=' + majorHaplo + '*) ---');
    start = Date.now();

    const optimizedRes = await pool.query(`
    SELECT kit_number, haplogroup,
           public.calculate_genetic_distance($1::jsonb, markers, 37) as gd
    FROM ystr_profiles
    WHERE marker_signature && public.generate_marker_signature($1::jsonb)
      AND markers ?& (SELECT ARRAY_AGG(key) FROM jsonb_object_keys($1::jsonb) key)
      AND LEFT(UPPER(haplogroup), 1) = $3
      AND public.calculate_genetic_distance($1::jsonb, markers, 37) <= $2
    ORDER BY gd ASC
    LIMIT 100
  `, [queryJson, maxDistance, majorHaplo]);

    const optimizedTime = Date.now() - start;
    console.log('Time:', optimizedTime, 'ms');
    console.log('Matches:', optimizedRes.rows.length);

    // 5. HYBRID: Сначала та же Hg, потом остальные (если нужно)
    console.log('\n--- HYBRID (Hg=' + majorHaplo + '* + fallback) ---');
    start = Date.now();

    // Шаг 1: Быстрый поиск в той же haplogroup
    const hybridPrimaryRes = await pool.query(`
    SELECT kit_number, haplogroup,
           public.calculate_genetic_distance($1::jsonb, markers, 37) as gd
    FROM ystr_profiles
    WHERE marker_signature && public.generate_marker_signature($1::jsonb)
      AND markers ?& (SELECT ARRAY_AGG(key) FROM jsonb_object_keys($1::jsonb) key)
      AND LEFT(UPPER(haplogroup), 1) = $3
      AND public.calculate_genetic_distance($1::jsonb, markers, 37) <= $2
    ORDER BY gd ASC
    LIMIT 100
  `, [queryJson, maxDistance, majorHaplo]);

    let hybridResults = hybridPrimaryRes.rows;

    // Шаг 2: Если нашли мало - ищем в других haplogroups
    if (hybridResults.length < 100) {
        const remaining = 100 - hybridResults.length;
        const excludeKits = hybridResults.map(r => r.kit_number);

        const hybridSecondaryRes = await pool.query(`
      SELECT kit_number, haplogroup,
             public.calculate_genetic_distance($1::jsonb, markers, 37) as gd
      FROM ystr_profiles
      WHERE marker_signature && public.generate_marker_signature($1::jsonb)
        AND markers ?& (SELECT ARRAY_AGG(key) FROM jsonb_object_keys($1::jsonb) key)
        AND (LEFT(UPPER(haplogroup), 1) != $3 OR haplogroup IS NULL OR haplogroup = '')
        AND public.calculate_genetic_distance($1::jsonb, markers, 37) <= $2
        AND kit_number != ALL($4)
      ORDER BY gd ASC
      LIMIT $5
    `, [queryJson, maxDistance, majorHaplo, excludeKits, remaining]);

        hybridResults = [...hybridResults, ...hybridSecondaryRes.rows];
    }

    // Сортируем общий результат
    hybridResults.sort((a, b) => a.gd - b.gd);
    hybridResults = hybridResults.slice(0, 100);

    const hybridTime = Date.now() - start;
    console.log('Time:', hybridTime, 'ms');
    console.log('Matches:', hybridResults.length);

    // 6. Сравнение результатов
    console.log('\n--- АНАЛИЗ ТОЧНОСТИ ---');

    const baselineKits = new Set(baselineRes.rows.map(r => r.kit_number));
    const optimizedKits = new Set(optimizedRes.rows.map(r => r.kit_number));
    const hybridKits = new Set(hybridResults.map(r => r.kit_number));

    const optimizedOverlap = [...baselineKits].filter(k => optimizedKits.has(k)).length;
    const hybridOverlap = [...baselineKits].filter(k => hybridKits.has(k)).length;

    console.log('\nБаза сравнения: Baseline (' + baselineRes.rows.length + ' matches)');
    console.log('Optimized: совпадает', optimizedOverlap, 'из', baselineRes.rows.length,
        `(${(optimizedOverlap / baselineRes.rows.length * 100).toFixed(1)}%)`);
    console.log('Hybrid: совпадает', hybridOverlap, 'из', baselineRes.rows.length,
        `(${(hybridOverlap / baselineRes.rows.length * 100).toFixed(1)}%)`);

    // 7. Что потеряли в Optimized?
    const lostInOptimized = [...baselineKits].filter(k => !optimizedKits.has(k));
    if (lostInOptimized.length > 0) {
        console.log('\n⚠️  Потеряно в Optimized:', lostInOptimized.length);
        const lostDetails = baselineRes.rows.filter(r => lostInOptimized.includes(r.kit_number));
        console.log('   Примеры потерянных:');
        for (const r of lostDetails.slice(0, 5)) {
            console.log(`   - ${r.kit_number}: GD=${r.gd}, Hg=${r.haplogroup || 'NULL'}`);
        }
    }

    // 8. ИТОГ
    console.log('\n' + '='.repeat(60));
    console.log('📈 ИТОГОВЫЕ РЕЗУЛЬТАТЫ:');
    console.log('='.repeat(60));

    console.log('\n| Метод | Время (ms) | Speedup | Точность |');
    console.log('|-------|-----------|---------|----------|');
    console.log(`| Baseline | ${baselineTime} | 1.00x | 100% |`);
    console.log(`| Optimized (Hg only) | ${optimizedTime} | ${(baselineTime / optimizedTime).toFixed(2)}x | ${(optimizedOverlap / baselineRes.rows.length * 100).toFixed(1)}% |`);
    console.log(`| Hybrid | ${hybridTime} | ${(baselineTime / hybridTime).toFixed(2)}x | ${(hybridOverlap / baselineRes.rows.length * 100).toFixed(1)}% |`);

    // 9. Рекомендация
    console.log('\n💡 РЕКОМЕНДАЦИЯ:');
    if (hybridOverlap === baselineRes.rows.length) {
        console.log('✅ HYBRID подход даёт 100% точность с ' + (baselineTime / hybridTime).toFixed(1) + 'x ускорением');
        console.log('   Можно безопасно использовать в production.');
    } else if (hybridOverlap >= baselineRes.rows.length * 0.99) {
        console.log('🟡 HYBRID подход даёт 99%+ точность с ' + (baselineTime / hybridTime).toFixed(1) + 'x ускорением');
        console.log('   Потеря минимальна, приемлемо для большинства случаев.');
    } else {
        console.log('🔴 Haplogroup фильтрация теряет значимые результаты.');
        console.log('   Не рекомендуется без дополнительных мер.');
    }

    await pool.end();
}

testHaplogroupFiltering().catch(e => { console.error(e); process.exit(1); });
