/**
 * useSessionCache - Hook for caching matches in localStorage (Session Mode)
 * 
 * Allows working with a cached subset of matches for faster filtering/sorting
 * without re-querying the backend.
 */
import { useState, useCallback, useEffect } from "react";
import type { STRMatch } from "@/utils/constants";

const SESSION_CACHE_KEY = "str_session_cache";
const SESSION_MAX_PROFILES = 2000; // localStorage limit safety

interface SessionCache {
  matches: STRMatch[];
  timestamp: number;
  queryKitNumber?: string;
}

interface UseSessionCacheReturn {
  sessionMode: boolean;
  setSessionMode: (enabled: boolean) => void;
  cachedMatches: STRMatch[];
  cacheMatches: (matches: STRMatch[], queryKitNumber?: string) => void;
  clearCache: () => void;
  cacheInfo: {
    count: number;
    timestamp: Date | null;
    queryKitNumber?: string;
  };
}

export function useSessionCache(): UseSessionCacheReturn {
  const [sessionMode, setSessionModeState] = useState(false);
  const [cachedMatches, setCachedMatches] = useState<STRMatch[]>([]);
  const [cacheTimestamp, setCacheTimestamp] = useState<Date | null>(null);
  const [cacheQueryKit, setCacheQueryKit] = useState<string | undefined>();

  // Load cache from localStorage on mount
  useEffect(() => {
    try {
      const stored = localStorage.getItem(SESSION_CACHE_KEY);
      if (stored) {
        const data: SessionCache = JSON.parse(stored);
        setCachedMatches(data.matches);
        setCacheTimestamp(new Date(data.timestamp));
        setCacheQueryKit(data.queryKitNumber);
        console.log(`📦 Session cache loaded: ${data.matches.length} profiles`);
      }
    } catch (e) {
      console.warn("Failed to load session cache:", e);
    }
  }, []);

  const setSessionMode = useCallback((enabled: boolean) => {
    setSessionModeState(enabled);
    console.log(`📦 Session mode: ${enabled ? "ON" : "OFF"}`);
  }, []);

  const cacheMatches = useCallback((matches: STRMatch[], queryKitNumber?: string) => {
    const limitedMatches = matches.slice(0, SESSION_MAX_PROFILES);
    
    const cache: SessionCache = {
      matches: limitedMatches,
      timestamp: Date.now(),
      queryKitNumber,
    };

    try {
      localStorage.setItem(SESSION_CACHE_KEY, JSON.stringify(cache));
      setCachedMatches(limitedMatches);
      setCacheTimestamp(new Date());
      setCacheQueryKit(queryKitNumber);
      console.log(`📦 Cached ${limitedMatches.length} matches to session`);
    } catch (e) {
      console.error("Failed to cache matches (localStorage full?):", e);
    }
  }, []);

  const clearCache = useCallback(() => {
    localStorage.removeItem(SESSION_CACHE_KEY);
    setCachedMatches([]);
    setCacheTimestamp(null);
    setCacheQueryKit(undefined);
    console.log("📦 Session cache cleared");
  }, []);

  return {
    sessionMode,
    setSessionMode,
    cachedMatches,
    cacheMatches,
    clearCache,
    cacheInfo: {
      count: cachedMatches.length,
      timestamp: cacheTimestamp,
      queryKitNumber: cacheQueryKit,
    },
  };
}
