/**
 * Benchmark: Сравнение подходов фильтрации для ускорения Y-STR matching
 * 
 * Тестируемые подходы:
 * 1. Текущий (baseline): marker_signature GIST + ?& operator + GD calc
 * 2. Bloom Filter (in-memory): JS-реализация для pre-filtering
 * 3. MinHash (in-memory): Similarity estimation перед SQL
 * 4. Signature-only: Только marker_signature без полного GD расчёта
 * 
 * Запуск: node scripts/benchmark_filtering.js
 */

const { Pool } = require('pg');
const crypto = require('crypto');

// DB Connection
const pool = new Pool({
    host: process.env.DB_HOST || 'localhost',
    port: parseInt(process.env.DB_PORT || '5432'),
    database: process.env.DB_NAME || 'ystr_matcher',
    user: process.env.DB_USER || 'postgres',
    password: process.env.DB_PASSWORD || 'postgres'
});

// ==================== BLOOM FILTER ====================
class BloomFilter {
    constructor(size = 1024, hashCount = 3) {
        this.size = size;
        this.hashCount = hashCount;
        this.bitArray = new Uint8Array(Math.ceil(size / 8));
    }

    _hash(value, seed) {
        const hash = crypto.createHash('md5')
            .update(value.toString() + seed.toString())
            .digest();
        return hash.readUInt32LE(0) % this.size;
    }

    add(value) {
        for (let i = 0; i < this.hashCount; i++) {
            const pos = this._hash(value, i);
            this.bitArray[Math.floor(pos / 8)] |= (1 << (pos % 8));
        }
    }

    mightContain(value) {
        for (let i = 0; i < this.hashCount; i++) {
            const pos = this._hash(value, i);
            if (!(this.bitArray[Math.floor(pos / 8)] & (1 << (pos % 8)))) {
                return false;
            }
        }
        return true;
    }

    // Проверка пересечения с другим фильтром
    mightIntersect(other) {
        for (let i = 0; i < this.bitArray.length; i++) {
            if (this.bitArray[i] & other.bitArray[i]) {
                return true;
            }
        }
        return false;
    }
}

// ==================== MINHASH ====================
class MinHash {
    constructor(numHashes = 128) {
        this.numHashes = numHashes;
        this.seeds = Array.from({ length: numHashes }, (_, i) => i * 0x9E3779B9);
    }

    _hash(value, seed) {
        const hash = crypto.createHash('md5')
            .update(value.toString())
            .digest();
        return (hash.readUInt32LE(0) ^ seed) >>> 0;
    }

    computeSignature(markers) {
        const signature = new Uint32Array(this.numHashes).fill(0xFFFFFFFF);

        const entries = Object.entries(markers).filter(([_, v]) => v && v !== '');

        for (const [marker, value] of entries) {
            const element = `${marker}:${value}`;
            for (let i = 0; i < this.numHashes; i++) {
                const h = this._hash(element, this.seeds[i]);
                if (h < signature[i]) {
                    signature[i] = h;
                }
            }
        }
        return signature;
    }

    estimateSimilarity(sig1, sig2) {
        let matches = 0;
        for (let i = 0; i < this.numHashes; i++) {
            if (sig1[i] === sig2[i]) matches++;
        }
        return matches / this.numHashes;
    }
}

// ==================== BENCHMARK HELPERS ====================
async function getRandomProfile() {
    const result = await pool.query(`
    SELECT kit_number, markers 
    FROM ystr_profiles 
    WHERE markers IS NOT NULL AND jsonb_typeof(markers) = 'object'
    ORDER BY RANDOM() 
    LIMIT 1
  `);
    return result.rows[0];
}

async function getAllProfiles(limit = 10000) {
    const result = await pool.query(`
    SELECT kit_number, markers, haplogroup 
    FROM ystr_profiles 
    LIMIT $1
  `, [limit]);
    return result.rows;
}

// ==================== BENCHMARK TESTS ====================

/**
 * Test 1: Baseline - текущий SQL подход
 */
async function benchmarkBaseline(queryMarkers, maxDistance = 10) {
    const start = Date.now();

    const result = await pool.query(`
    SELECT kit_number, 
           public.calculate_genetic_distance($1::jsonb, markers, 37) as gd
    FROM ystr_profiles
    WHERE marker_signature && public.generate_marker_signature($1::jsonb)
      AND markers ?& (SELECT ARRAY_AGG(key) FROM jsonb_object_keys($1::jsonb) key)
      AND public.calculate_genetic_distance($1::jsonb, markers, 37) <= $2
    ORDER BY gd ASC
    LIMIT 100
  `, [JSON.stringify(queryMarkers), maxDistance]);

    return {
        name: 'Baseline (SQL GIST)',
        time: Date.now() - start,
        matches: result.rows.length,
        candidatesFiltered: 'N/A (done in SQL)'
    };
}

/**
 * Test 2: Bloom Filter pre-filtering
 */
async function benchmarkBloomFilter(queryMarkers, allProfiles, maxDistance = 10) {
    const start = Date.now();

    // 1. Создаём Bloom filter для query
    const queryBloom = new BloomFilter(2048, 5);
    for (const [marker, value] of Object.entries(queryMarkers)) {
        if (value && value !== '') {
            queryBloom.add(`${marker}:${value}`);
            // Добавляем близкие значения для fuzzy matching
            const numVal = parseFloat(value);
            if (!isNaN(numVal)) {
                queryBloom.add(`${marker}:${numVal - 1}`);
                queryBloom.add(`${marker}:${numVal + 1}`);
            }
        }
    }

    // 2. Pre-filter candidates в памяти
    const candidates = [];
    for (const profile of allProfiles) {
        const profileBloom = new BloomFilter(2048, 5);
        for (const [marker, value] of Object.entries(profile.markers || {})) {
            if (value && value !== '') {
                profileBloom.add(`${marker}:${value}`);
            }
        }

        if (queryBloom.mightIntersect(profileBloom)) {
            candidates.push(profile);
        }
    }

    const filterTime = Date.now() - start;

    // 3. SQL только для candidates
    if (candidates.length === 0) {
        return {
            name: 'Bloom Filter',
            time: Date.now() - start,
            matches: 0,
            candidatesFiltered: allProfiles.length - candidates.length
        };
    }

    const kitNumbers = candidates.map(c => c.kit_number);
    const result = await pool.query(`
    SELECT kit_number,
           public.calculate_genetic_distance($1::jsonb, markers, 37) as gd
    FROM ystr_profiles
    WHERE kit_number = ANY($2)
      AND public.calculate_genetic_distance($1::jsonb, markers, 37) <= $3
    ORDER BY gd ASC
    LIMIT 100
  `, [JSON.stringify(queryMarkers), kitNumbers, maxDistance]);

    return {
        name: 'Bloom Filter',
        time: Date.now() - start,
        matches: result.rows.length,
        candidatesFiltered: allProfiles.length - candidates.length,
        filterTimeMs: filterTime
    };
}

/**
 * Test 3: MinHash pre-filtering
 */
async function benchmarkMinHash(queryMarkers, allProfiles, maxDistance = 10) {
    const start = Date.now();

    const minhash = new MinHash(64); // 64 хэшей для баланса скорость/точность

    // 1. MinHash сигнатура для query
    const querySig = minhash.computeSignature(queryMarkers);

    // 2. Pre-filter: отсеиваем профили с низкой similarity
    const minSimilarity = 0.3; // ~30% совпадений для грубой фильтрации
    const candidates = [];

    for (const profile of allProfiles) {
        const profileSig = minhash.computeSignature(profile.markers || {});
        const similarity = minhash.estimateSimilarity(querySig, profileSig);

        if (similarity >= minSimilarity) {
            candidates.push(profile);
        }
    }

    const filterTime = Date.now() - start;

    // 3. SQL только для candidates
    if (candidates.length === 0) {
        return {
            name: 'MinHash',
            time: Date.now() - start,
            matches: 0,
            candidatesFiltered: allProfiles.length - candidates.length
        };
    }

    const kitNumbers = candidates.map(c => c.kit_number);
    const result = await pool.query(`
    SELECT kit_number,
           public.calculate_genetic_distance($1::jsonb, markers, 37) as gd
    FROM ystr_profiles
    WHERE kit_number = ANY($2)
      AND public.calculate_genetic_distance($1::jsonb, markers, 37) <= $3
    ORDER BY gd ASC
    LIMIT 100
  `, [JSON.stringify(queryMarkers), kitNumbers, maxDistance]);

    return {
        name: 'MinHash',
        time: Date.now() - start,
        matches: result.rows.length,
        candidatesFiltered: allProfiles.length - candidates.length,
        filterTimeMs: filterTime
    };
}

/**
 * Test 4: Signature-Only (без полного GD расчёта в WHERE)
 */
async function benchmarkSignatureOnly(queryMarkers, maxDistance = 10) {
    const start = Date.now();

    // Только signature filtering, потом расчёт GD
    const result = await pool.query(`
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
  `, [JSON.stringify(queryMarkers), maxDistance]);

    return {
        name: 'Signature-Only + Post-GD',
        time: Date.now() - start,
        matches: result.rows.length,
        candidatesFiltered: 'CTE limited to 5000'
    };
}

// ==================== MAIN RUNNER ====================
async function runBenchmarks() {
    console.log('🧬 Y-STR Filtering Benchmark\n');
    console.log('='.repeat(60));

    try {
        // 1. Получаем тестовые данные
        console.log('\n📊 Загрузка тестовых данных...');
        const testProfile = await getRandomProfile();
        console.log(`   Query kit: ${testProfile.kit_number}`);

        const allProfiles = await getAllProfiles(10000);
        console.log(`   Loaded ${allProfiles.length} profiles для in-memory тестов\n`);

        const queryMarkers = testProfile.markers;
        const maxDistance = 10;

        // 2. Прогрев
        console.log('🔥 Прогрев (1 запрос)...');
        await benchmarkBaseline(queryMarkers, maxDistance);

        // 3. Запуск бенчмарков
        console.log('\n🚀 Запуск бенчмарков (по 3 итерации каждый):\n');

        const results = [];
        const iterations = 3;

        for (const benchFn of [
            () => benchmarkBaseline(queryMarkers, maxDistance),
            () => benchmarkBloomFilter(queryMarkers, allProfiles, maxDistance),
            () => benchmarkMinHash(queryMarkers, allProfiles, maxDistance),
            () => benchmarkSignatureOnly(queryMarkers, maxDistance)
        ]) {
            const times = [];
            let lastResult;

            for (let i = 0; i < iterations; i++) {
                lastResult = await benchFn();
                times.push(lastResult.time);
            }

            const avgTime = Math.round(times.reduce((a, b) => a + b, 0) / iterations);
            results.push({
                ...lastResult,
                avgTime,
                times
            });
        }

        // 4. Вывод результатов
        console.log('\n' + '='.repeat(60));
        console.log('📈 РЕЗУЛЬТАТЫ:');
        console.log('='.repeat(60));

        console.log('\n| Метод | Avg Time (ms) | Matches | Filtered | Speedup |');
        console.log('|-------|---------------|---------|----------|---------|');

        const baselineTime = results[0].avgTime;

        for (const r of results) {
            const speedup = (baselineTime / r.avgTime).toFixed(2);
            console.log(`| ${r.name.padEnd(25)} | ${r.avgTime.toString().padStart(5)} | ${r.matches.toString().padStart(7)} | ${String(r.candidatesFiltered).padStart(8)} | ${speedup}x |`);
        }

        // 5. Рекомендации
        console.log('\n' + '='.repeat(60));
        console.log('💡 АНАЛИЗ:');
        console.log('='.repeat(60));

        const fastest = results.reduce((a, b) => a.avgTime < b.avgTime ? a : b);

        console.log(`\n✅ Самый быстрый: ${fastest.name} (${fastest.avgTime}ms)`);

        if (results[0].avgTime < 100) {
            console.log('\n📌 Вывод: Текущий SQL подход уже достаточно быстрый (<100ms).');
            console.log('   Bloom/MinHash добавят overhead и не дадут значительного выигрыша.');
        } else if (results[1].avgTime < results[0].avgTime * 0.7) {
            console.log('\n📌 Вывод: Bloom Filter может дать ~30%+ ускорение.');
            console.log('   Рекомендуется использовать для pre-caching сессий.');
        } else if (results[2].avgTime < results[0].avgTime * 0.7) {
            console.log('\n📌 Вывод: MinHash эффективен для similarity-based pre-filtering.');
            console.log('   Подходит для случаев с большим maxDistance.');
        }

    } catch (error) {
        console.error('❌ Error:', error);
    } finally {
        await pool.end();
    }
}

// Run
runBenchmarks();
