/**
 * Детальная проверка Signature-Only + Post-GD подхода
 */
const { Pool } = require('pg');

const pool = new Pool({
    host: 'localhost', port: 5432,
    database: 'ystr_matcher', user: 'postgres', password: 'postgres'
});

async function verify() {
    console.log('🔬 Детальная проверка Signature-Only + Post-GD\n');

    // 1. Получаем случайный профиль
    const profileRes = await pool.query(`
    SELECT kit_number, markers FROM ystr_profiles 
    WHERE markers IS NOT NULL ORDER BY RANDOM() LIMIT 1
  `);
    const query = profileRes.rows[0];
    console.log('Query kit:', query.kit_number);
    console.log('Markers count:', Object.keys(query.markers).length);

    const maxDistance = 10;
    const queryJson = JSON.stringify(query.markers);

    // 2. BASELINE: Текущий подход (как в matchingService)
    console.log('\n--- BASELINE (текущий подход) ---');
    let start = Date.now();

    const baselineRes = await pool.query(`
    SELECT kit_number, 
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
    console.log('First 5 matches:', baselineRes.rows.slice(0, 5).map(r => r.kit_number + ':' + r.gd));

    // 3. SIGNATURE-ONLY: С CTE
    console.log('\n--- SIGNATURE-ONLY + Post-GD ---');
    start = Date.now();

    const sigOnlyRes = await pool.query(`
    WITH candidates AS (
      SELECT kit_number, markers
      FROM ystr_profiles
      WHERE marker_signature && public.generate_marker_signature($1::jsonb)
        AND markers ?& (SELECT ARRAY_AGG(key) FROM jsonb_object_keys($1::jsonb) key)
      LIMIT 5000
    )
    SELECT kit_number,
           public.calculate_genetic_distance($1::jsonb, markers, 37) as gd
    FROM candidates
    WHERE public.calculate_genetic_distance($1::jsonb, markers, 37) <= $2
    ORDER BY gd ASC
    LIMIT 100
  `, [queryJson, maxDistance]);

    const sigOnlyTime = Date.now() - start;
    console.log('Time:', sigOnlyTime, 'ms');
    console.log('Matches:', sigOnlyRes.rows.length);
    console.log('First 5 matches:', sigOnlyRes.rows.slice(0, 5).map(r => r.kit_number + ':' + r.gd));

    // 4. Сравнение результатов
    console.log('\n--- СРАВНЕНИЕ РЕЗУЛЬТАТОВ ---');
    const baselineKits = new Set(baselineRes.rows.map(r => r.kit_number));
    const sigOnlyKits = new Set(sigOnlyRes.rows.map(r => r.kit_number));

    const inBoth = [...baselineKits].filter(k => sigOnlyKits.has(k)).length;
    const onlyInBaseline = [...baselineKits].filter(k => !sigOnlyKits.has(k));
    const onlyInSigOnly = [...sigOnlyKits].filter(k => !baselineKits.has(k));

    console.log('В обоих результатах:', inBoth);
    console.log('Только в Baseline:', onlyInBaseline.length, onlyInBaseline.slice(0, 5));
    console.log('Только в SigOnly:', onlyInSigOnly.length, onlyInSigOnly.slice(0, 5));

    // 5. Проверим сколько кандидатов всего
    const candidateCount = await pool.query(`
    SELECT COUNT(*) FROM ystr_profiles
    WHERE marker_signature && public.generate_marker_signature($1::jsonb)
      AND markers ?& (SELECT ARRAY_AGG(key) FROM jsonb_object_keys($1::jsonb) key)
  `, [queryJson]);
    console.log('\nВсего кандидатов (signature match):', candidateCount.rows[0].count);

    // 6. Повторный прогон для стабильности
    console.log('\n--- ПОВТОРНЫЙ ПРОГОН (5 итераций каждый) ---');

    const times = { baseline: [], sigOnly: [] };
    for (let i = 0; i < 5; i++) {
        start = Date.now();
        await pool.query(`
      SELECT kit_number, public.calculate_genetic_distance($1::jsonb, markers, 37) as gd
      FROM ystr_profiles
      WHERE marker_signature && public.generate_marker_signature($1::jsonb)
        AND markers ?& (SELECT ARRAY_AGG(key) FROM jsonb_object_keys($1::jsonb) key)
        AND public.calculate_genetic_distance($1::jsonb, markers, 37) <= $2
      ORDER BY gd LIMIT 100
    `, [queryJson, maxDistance]);
        times.baseline.push(Date.now() - start);

        start = Date.now();
        await pool.query(`
      WITH candidates AS (
        SELECT kit_number, markers FROM ystr_profiles
        WHERE marker_signature && public.generate_marker_signature($1::jsonb)
          AND markers ?& (SELECT ARRAY_AGG(key) FROM jsonb_object_keys($1::jsonb) key)
        LIMIT 5000
      )
      SELECT kit_number, public.calculate_genetic_distance($1::jsonb, markers, 37) as gd
      FROM candidates
      WHERE public.calculate_genetic_distance($1::jsonb, markers, 37) <= $2
      ORDER BY gd LIMIT 100
    `, [queryJson, maxDistance]);
        times.sigOnly.push(Date.now() - start);
    }

    console.log('Baseline times:', times.baseline.join(', '), 'ms');
    console.log('           avg:', Math.round(times.baseline.reduce((a, b) => a + b) / 5), 'ms');
    console.log('SigOnly times:', times.sigOnly.join(', '), 'ms');
    console.log('         avg:', Math.round(times.sigOnly.reduce((a, b) => a + b) / 5), 'ms');

    const avgBaseline = times.baseline.reduce((a, b) => a + b) / 5;
    const avgSigOnly = times.sigOnly.reduce((a, b) => a + b) / 5;

    console.log('\n=== ИТОГОВЫЙ РЕЗУЛЬТАТ ===');
    console.log('Baseline avg:', Math.round(avgBaseline), 'ms');
    console.log('SigOnly avg:', Math.round(avgSigOnly), 'ms');
    console.log('Speedup:', (avgBaseline / avgSigOnly).toFixed(2) + 'x');
    console.log('Результаты совпадают:', inBoth === Math.min(baselineRes.rows.length, sigOnlyRes.rows.length) ? '✅ ДА' : '⚠️ ЧАСТИЧНО');

    // 7. ВАЖНО: Проверка потери данных при LIMIT 5000
    if (parseInt(candidateCount.rows[0].count) > 5000) {
        console.log('\n⚠️  ВНИМАНИЕ: Кандидатов больше 5000, LIMIT может обрезать результаты!');
        console.log('    Рекомендуется увеличить LIMIT или добавить ORDER BY перед ним.');
    }

    await pool.end();
}

verify().catch(e => { console.error(e); process.exit(1); });
