-- MIGRATE: Strict Query-Subset Matching (010)
-- Reason: Enforce that candidates must possess ALL markers present in the Query (within the panel).
-- Replaces 80% rule with 100% Query-Coverage rule.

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
    query_sig INTEGER[];
    query_keys TEXT[];
BEGIN
    -- Generate signature for query (still useful for coarse filtering)
    query_sig := public.generate_marker_signature(query_markers);

    -- Extract keys from query_markers to enforce strict subset
    -- We only care about keys that are actually present (not empty string)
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
        public.calculate_genetic_distance(query_markers, p.markers, marker_count) as distance,
        (
            -- compared_markers will basically be equal to array_length(query_keys)
            -- if the subset condition is met, but we keep the calculation for correctness
            SELECT COUNT(*)
            FROM (
                SELECT k
                FROM jsonb_object_keys(query_markers) k
                WHERE query_markers->>k != '' AND query_markers->>k IS NOT NULL
                  AND p.markers->>k != '' AND p.markers->>k IS NOT NULL
                LIMIT marker_count
            ) common_markers
        )::INTEGER as compared
    FROM public.ystr_profiles p
    WHERE 
        -- Coarse filter using GIST index
        p.marker_signature && query_sig
        
        -- STRICT SUBSET RULE: Candidate markers must contain ALL query keys
        -- The ?& operator checks if all strings in the array exist as top-level keys
        AND p.markers ?& query_keys

        -- Refine filter (Distance)
        AND public.calculate_genetic_distance(query_markers, p.markers, marker_count) <= max_distance
        
        -- Optional Haplogroup Filter
        AND (haplogroup_filter IS NULL OR p.haplogroup = haplogroup_filter)
        
    ORDER BY distance ASC
    LIMIT max_results;
END;
$$ PARALLEL SAFE;
