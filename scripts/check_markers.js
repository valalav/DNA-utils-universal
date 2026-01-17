const { Pool } = require('pg');
const pool = new Pool({ host: 'localhost', port: 5432, database: 'ystr_matcher', user: 'postgres', password: 'postgres' });

async function test() {
    const res = await pool.query('SELECT markers FROM ystr_profiles WHERE kit_number = $1', ['YF143303']);
    const markers = res.rows[0].markers;

    // Check for non-numeric values (from matchingService line 129)
    const regex = /^[0-9]+(\.[0-9]+)?(-[0-9]+(\.[0-9]+)?)?$/;

    console.log('Checking', Object.keys(markers).length, 'markers...');

    let invalid = [];
    for (const [marker, value] of Object.entries(markers)) {
        if (value && !regex.test(value.toString())) {
            invalid.push({ marker, value });
        }
    }

    if (invalid.length > 0) {
        console.log('FOUND INVALID MARKERS:', invalid.length);
        invalid.forEach(i => console.log(' -', i.marker, '=', JSON.stringify(i.value)));
    } else {
        console.log('All markers are valid');
    }

    await pool.end();
}
test();
