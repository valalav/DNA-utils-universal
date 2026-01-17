const { Pool } = require('pg');
const pool = new Pool({ host: 'localhost', port: 5432, database: 'ystr_matcher', user: 'postgres', password: 'postgres' });

async function test() {
    // Загружаем профиль YF143303
    const res = await pool.query('SELECT markers FROM ystr_profiles WHERE kit_number = $1', ['YF143303']);
    if (!res.rows[0]) { console.log('Profile not found'); await pool.end(); return; }

    const markers = res.rows[0].markers;
    console.log('Found markers:', Object.keys(markers).length);

    // Проверяем пустые значения
    const empty = Object.entries(markers).filter(([k, v]) => !v || v === '' || v === '-');
    console.log('Empty/dash markers:', empty.length);
    if (empty.length > 0) console.log('Examples:', empty.slice(0, 5));

    // Пробуем find_matches_strict с 8 параметрами
    console.log('\nTesting find_matches_strict with 8 params...');
    try {
        const result = await pool.query(
            'SELECT COUNT(*) FROM find_matches_strict($1::jsonb, 10, 100, 37, NULL, false, false, false)',
            [JSON.stringify(markers)]
        );
        console.log('Search works! Count:', result.rows[0].count);
    } catch (e) {
        console.error('Search FAILED:', e.message);
    }

    await pool.end();
}
test();
