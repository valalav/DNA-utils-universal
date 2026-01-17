-- ROLLBACK: Haplogroup Pre-filtering Optimization (012)
-- Restores the original find_matches_strict function

-- Step 1: Drop the new function with 8 parameters
DROP FUNCTION IF EXISTS public.find_matches_strict(jsonb, integer, integer, integer, text, boolean, boolean, boolean);

-- Step 2: Rename backup function back to original name
-- Note: We need to recreate with 7 params since ALTER FUNCTION RENAME doesn't work well with overloads
CREATE OR REPLACE FUNCTION public.find_matches_strict(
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

-- Step 3: Drop the backup function (optional, cleanup)
DROP FUNCTION IF EXISTS public.find_matches_strict_v1(jsonb, integer, integer, integer, text, boolean, boolean);

-- Step 4: Drop the index (optional, cleanup)
DROP INDEX IF EXISTS idx_ystr_profiles_major_haplo;

-- Done! Original state restored.
