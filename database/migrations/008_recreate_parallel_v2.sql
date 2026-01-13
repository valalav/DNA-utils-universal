-- Recreate Parallel Optimized Schema (V2 logic)
-- 1. Create function for signature (explicit public schema)
CREATE OR REPLACE FUNCTION public.generate_marker_signature(markers JSONB)
RETURNS INTEGER[] AS $$
DECLARE
    key text;
    val text;
    sig integer[];
    hash_val integer;
BEGIN
    sig := ARRAY[]::integer[];
    FOR key, val IN SELECT * FROM jsonb_each_text(markers)
    LOOP
        IF val IS NOT NULL AND val != '' THEN
            hash_val := hashtext(key || ':' || val);
            sig := sig || hash_val;
        END IF;
    END LOOP;
    RETURN public.sort(public.uniq(sig));
END;
$$ LANGUAGE plpgsql IMMUTABLE PARALLEL SAFE;

-- 2. Add Generated Column
ALTER TABLE public.ystr_profiles 
ADD COLUMN marker_signature INTEGER[] GENERATED ALWAYS AS (
    public.generate_marker_signature(markers)
) STORED;

-- 3. Create GIST Index
CREATE INDEX idx_ystr_profiles_signature 
ON public.ystr_profiles 
USING GIST (marker_signature gist__intbig_ops);

-- 4. Create V2 Parallel Function
-- Call this function instead of find_matches_batch to use the optimized path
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
    ORDER BY distance ASC
    LIMIT max_results;
END;
$$ PARALLEL SAFE;
$$ PARALLEL SAFE;
