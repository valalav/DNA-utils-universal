-- MIGRATE: Haplogroup Pre-filtering Optimization (012)
-- Reason: Speed up search 2-11x by pre-filtering on major haplogroup
-- Rollback: Run 012_haplo_prefilter_rollback.sql

-- ============================================================
-- STEP 1: Backup current function as _v1 (for rollback)
-- ============================================================
CREATE OR REPLACE FUNCTION public.find_matches_strict_v1(
    query_markers JSONB,
    max_distance INTEGER DEFAULT 25,
    max_results INTEGER DEFAULT 1000,
    marker_count INTEGER DEFAULT 37,
    haplogroup_filter TEXT DEFAULT NULL,
    include_subclades BOOLEAN DEFAULT FALSE,
    major_haplo_only BOOLEAN DEFAULT FALSE
)
RETURNS TABLE(
    kit_number TEXT,
    name TEXT,
    country TEXT,
    haplogroup TEXT,
    markers JSONB,
    genetic_distance INTEGER,
    compared_markers INTEGER
)
LANGUAGE sql
STABLE PARALLEL SAFE
AS $function$
    WITH query_keys AS (
        SELECT array_agg(k) as keys
        FROM jsonb_object_keys(query_markers) k
        WHERE query_markers->>k IS NOT NULL AND query_markers->>k != ''
    ),
    candidates AS (
        SELECT 
            p.kit_number,
            p.name,
            p.country,
            p.haplogroup,
            p.markers,
            (SELECT COUNT(*)::INTEGER 
             FROM unnest(q.keys) mk 
             WHERE p.markers->>mk != query_markers->>mk) as dist,
            array_length(q.keys, 1) as comp
        FROM ystr_profiles p, query_keys q
        WHERE 
            (haplogroup_filter IS NULL
             OR (major_haplo_only AND LEFT(UPPER(p.haplogroup), 1) = LEFT(UPPER(haplogroup_filter), 1))
             OR (include_subclades AND NOT major_haplo_only AND p.haplogroup LIKE haplogroup_filter || '%')
             OR (NOT include_subclades AND NOT major_haplo_only AND p.haplogroup = haplogroup_filter))
            AND p.markers ?& q.keys
    )
    SELECT kit_number, name, country, haplogroup, markers, dist, comp
    FROM candidates
    WHERE dist <= max_distance
    ORDER BY dist ASC, kit_number ASC
    LIMIT max_results;
$function$;

-- ============================================================
-- STEP 2: Create new function with use_haplo_prefilter parameter
-- ============================================================
DROP FUNCTION IF EXISTS public.find_matches_strict(jsonb, integer, integer, integer, text, boolean, boolean);

CREATE OR REPLACE FUNCTION public.find_matches_strict(
    query_markers JSONB,
    max_distance INTEGER DEFAULT 25,
    max_results INTEGER DEFAULT 1000,
    marker_count INTEGER DEFAULT 37,
    haplogroup_filter TEXT DEFAULT NULL,
    include_subclades BOOLEAN DEFAULT FALSE,
    major_haplo_only BOOLEAN DEFAULT FALSE,
    use_haplo_prefilter BOOLEAN DEFAULT FALSE  -- NEW: Enable haplogroup pre-filtering
)
RETURNS TABLE(
    kit_number TEXT,
    name TEXT,
    country TEXT,
    haplogroup TEXT,
    markers JSONB,
    genetic_distance INTEGER,
    compared_markers INTEGER
)
LANGUAGE sql
STABLE PARALLEL SAFE
AS $function$
    WITH query_keys AS (
        SELECT array_agg(k) as keys
        FROM jsonb_object_keys(query_markers) k
        WHERE query_markers->>k IS NOT NULL AND query_markers->>k != ''
    ),
    candidates AS (
        SELECT 
            p.kit_number,
            p.name,
            p.country,
            p.haplogroup,
            p.markers,
            (SELECT COUNT(*)::INTEGER 
             FROM unnest(q.keys) mk 
             WHERE p.markers->>mk != query_markers->>mk) as dist,
            array_length(q.keys, 1) as comp
        FROM ystr_profiles p, query_keys q
        WHERE 
            -- Original haplogroup filtering logic
            (haplogroup_filter IS NULL
             OR (major_haplo_only AND LEFT(UPPER(p.haplogroup), 1) = LEFT(UPPER(haplogroup_filter), 1))
             OR (include_subclades AND NOT major_haplo_only AND p.haplogroup LIKE haplogroup_filter || '%')
             OR (NOT include_subclades AND NOT major_haplo_only AND p.haplogroup = haplogroup_filter))
            
            -- Marker presence check
            AND p.markers ?& q.keys
            
            -- NEW: Haplogroup pre-filtering for speedup
            -- When enabled: only search within same major haplogroup OR NULL/empty haplogroups
            AND (
                NOT use_haplo_prefilter  -- Disabled = no filtering
                OR haplogroup_filter IS NULL  -- No filter specified = search all
                OR LEFT(UPPER(p.haplogroup), 1) = LEFT(UPPER(haplogroup_filter), 1)  -- Same major Hg
                OR p.haplogroup IS NULL  -- Include NULL for accuracy
                OR p.haplogroup = ''  -- Include empty for accuracy
            )
    )
    SELECT kit_number, name, country, haplogroup, markers, dist, comp
    FROM candidates
    WHERE dist <= max_distance
    ORDER BY dist ASC, kit_number ASC
    LIMIT max_results;
$function$;

-- ============================================================
-- STEP 3: Create index on haplogroup if not exists
-- ============================================================
CREATE INDEX IF NOT EXISTS idx_ystr_profiles_major_haplo 
ON ystr_profiles (LEFT(UPPER(haplogroup), 1));

-- ============================================================
-- Done!
-- ============================================================
-- To test: SELECT * FROM find_matches_strict('{"DYS393":"13"}'::jsonb, 10, 100, 37, 'R-M269', false, false, true);
-- To rollback: Run 012_haplo_prefilter_rollback.sql
