-- MIGRATE: Enforce 80% Shared Marker Rule (Final)
-- Reason: Prevent low-quality matches (e.g. 1 shared marker).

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
BEGIN
    -- Generate signature for query
    query_sig := public.generate_marker_signature(query_markers);

    RETURN QUERY
    SELECT
        p.kit_number,
        p.name,
        p.country,
        p.haplogroup,
        p.markers,
        public.calculate_genetic_distance(query_markers, p.markers, marker_count) as distance,
        (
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
        -- Coarse filter using GIST index (Parallel Bitmap Heap Scan)
        p.marker_signature && query_sig
        -- Refine filter
        AND public.calculate_genetic_distance(query_markers, p.markers, marker_count) <= max_distance
        -- Optional Haplogroup Filter
        AND (haplogroup_filter IS NULL OR p.haplogroup = haplogroup_filter)
        -- Enforce 80% Shared Marker Rule
        AND (
            (
                SELECT COUNT(*)
                FROM (
                    SELECT k
                    FROM jsonb_object_keys(query_markers) k
                    WHERE query_markers->>k != '' AND query_markers->>k IS NOT NULL
                      AND p.markers->>k != '' AND p.markers->>k IS NOT NULL
                    LIMIT marker_count
                ) common
            )::FLOAT / GREATEST(marker_count, 1) >= 0.8
        )
    ORDER BY distance ASC
    LIMIT max_results;
END;
$$ PARALLEL SAFE;
