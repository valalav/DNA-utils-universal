-- MIGRATE: Optimize Search Performance for Node C (011)
-- Reason: Fix slow search (12s) by optimizing Distance Function and enabling Parallel Query.

-- 1. Force Parallel Workers
ALTER TABLE public.ystr_profiles SET (parallel_workers = 4);

-- 2. Create Optimized Distance Function (avoids repetitive JSON expansion)
-- Accepts explicit keys array to iterate, avoiding jsonb_object_keys() overhead
CREATE OR REPLACE FUNCTION public.calculate_genetic_distance_optimized(
    query_markers JSONB, 
    target_markers JSONB, 
    comparison_keys TEXT[]
)
RETURNS INTEGER
LANGUAGE plpgsql
IMMUTABLE PARALLEL SAFE
COST 100 -- Lower cost because we optimized it, but parallelism still good
AS $$
DECLARE
    key TEXT;
    val1 TEXT;
    val2 TEXT;
    differences INTEGER := 0;
BEGIN
    -- Iterate ONLY the pre-calculated common keys
    FOREACH key IN ARRAY comparison_keys
    LOOP
        val1 := query_markers->>key;
        val2 := target_markers->>key;

        -- If target is missing key (shouldn't happen with ?& filter, but safety check)
        -- OR values differ, increment distance
        IF val2 IS NOT NULL AND val1 != val2 THEN
            differences := differences + 1;
        END IF;
    END LOOP;

    RETURN differences;
END;
$$;

-- 3. Update Search Function to use Optimized Distance
DROP FUNCTION IF EXISTS public.find_matches_batch_optimized(jsonb, integer, integer, integer, text, boolean);

CREATE OR REPLACE FUNCTION public.find_matches_batch_optimized(
    query_markers JSONB,
    max_distance INTEGER DEFAULT 25,
    max_results INTEGER DEFAULT 1000,
    marker_count INTEGER DEFAULT 37,
    haplogroup_filter TEXT DEFAULT NULL,
    include_subclades BOOLEAN DEFAULT FALSE
) RETURNS TABLE (
    kit_number TEXT,
    name TEXT,
    country TEXT,
    haplogroup TEXT,
    markers JSONB,
    genetic_distance INTEGER,
    compared_markers INTEGER
)
LANGUAGE plpgsql
AS $$
DECLARE
    query_keys TEXT[];
BEGIN
    -- Extract keys from query_markers ONCE
    SELECT ARRAY_AGG(key) INTO query_keys
    FROM jsonb_object_keys(query_markers) key
    WHERE query_markers->>key != '' AND query_markers->>key IS NOT NULL;

    RETURN QUERY
    SELECT
        p.kit_number,
        p.name,
        p.country,
        p.haplogroup,
        p.markers,
        -- Use Optimized Function with pre-calculated keys
        public.calculate_genetic_distance_optimized(query_markers, p.markers, query_keys) as distance,
        -- Comparison count is just array length (since we enforce strict subset)
        array_length(query_keys, 1)::INTEGER as compared
    FROM public.ystr_profiles p
    WHERE 
        -- STRICT SUBSET RULE (GIN Index)
        p.markers ?& query_keys

        -- Refine filter (Distance using Optimized)
        AND public.calculate_genetic_distance_optimized(query_markers, p.markers, query_keys) <= max_distance
        
        -- Optional Haplogroup Filter
        AND (haplogroup_filter IS NULL OR p.haplogroup = haplogroup_filter)
        
    ORDER BY distance ASC
    LIMIT max_results;
END;
$$ PARALLEL SAFE;
