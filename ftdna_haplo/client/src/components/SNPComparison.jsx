import React, { useMemo, useState } from 'react';
import { ChevronDown, ChevronUp, GitCompare } from 'lucide-react';

/**
 * SNPComparison - Компонент для сравнения SNP/variants между FTDNA и YFull
 * Показывает три категории: Only FTDNA, Both, Only YFull
 */
const SNPComparison = ({ ftdnaVariants = [], yfullVariants = [], onSearch }) => {
    const [isExpanded, setIsExpanded] = useState(true);
    const [activeTab, setActiveTab] = useState('all');

    // Сравниваем variants и разделяем на категории
    const comparison = useMemo(() => {
        // Нормализуем названия SNP для сравнения
        const normalizeSNP = (name) => {
            if (!name) return '';
            return name.toUpperCase().replace(/[^A-Z0-9]/g, '');
        };

        // Build FTDNA lookup: normalized -> original name
        const ftdnaLookup = new Map(); // normalized -> original
        ftdnaVariants.forEach(v => {
            const snp = v.snp || v.variant;
            const normalized = normalizeSNP(snp);
            if (normalized && !ftdnaLookup.has(normalized)) {
                ftdnaLookup.set(normalized, snp);
            }
        });

        // Build YFull lookup with synonyms grouped by canonical name
        // Key: normalized main name, Value: { main, alts, allNormalized }
        const yfullCanonical = new Map(); // normalizedMain -> { main, alts }
        const yfullAnyToMain = new Map(); // anyNormalized -> normalizedMain (for lookup)

        yfullVariants.forEach(v => {
            const main = v.variant;
            const normalizedMain = normalizeSNP(main);
            if (!normalizedMain) return;

            const allNames = [main, ...(v.alternativeNames || [])];
            const allNormalized = allNames.map(normalizeSNP).filter(Boolean);

            // Store canonical entry
            yfullCanonical.set(normalizedMain, {
                main,
                alts: v.alternativeNames || [],
                allNormalized
            });

            // Map all names (including alts) to the main canonical name
            allNormalized.forEach(norm => {
                yfullAnyToMain.set(norm, normalizedMain);
            });
        });

        // Categorize SNPs
        const onlyFtdna = [];
        const both = [];
        const matchedYfullMains = new Set(); // Track which YFull mains were matched

        // Check each FTDNA SNP
        ftdnaLookup.forEach((originalName, normalized) => {
            const yfullMain = yfullAnyToMain.get(normalized);
            if (yfullMain && yfullCanonical.has(yfullMain)) {
                // Match found - add to both (only once per YFull canonical entry)
                if (!matchedYfullMains.has(yfullMain)) {
                    matchedYfullMains.add(yfullMain);
                    const yfullEntry = yfullCanonical.get(yfullMain);
                    both.push({
                        ftdna: originalName,
                        yfull: yfullEntry.main,
                        alts: yfullEntry.alts,
                        normalized
                    });
                }
            } else {
                // FTDNA only
                onlyFtdna.push(originalName);
            }
        });

        // Find YFull-only (canonical entries not matched)
        const onlyYfull = [];
        yfullCanonical.forEach((entry, normalizedMain) => {
            if (!matchedYfullMains.has(normalizedMain)) {
                onlyYfull.push(entry.main);
            }
        });

        return { onlyFtdna, both, onlyYfull };
    }, [ftdnaVariants, yfullVariants]);

    const tabs = [
        { id: 'all', label: 'All', count: comparison.onlyFtdna.length + comparison.both.length + comparison.onlyYfull.length },
        { id: 'ftdna', label: 'FTDNA Only', count: comparison.onlyFtdna.length, color: 'blue' },
        { id: 'both', label: 'Both', count: comparison.both.length, color: 'purple' },
        { id: 'yfull', label: 'YFull Only', count: comparison.onlyYfull.length, color: 'emerald' },
    ];

    const renderSNPChip = (snp, type) => {
        const baseClasses = "px-2 py-1 rounded text-sm cursor-pointer transition-all hover:scale-105";
        const colorClasses = {
            ftdna: "snp-chip snp-ftdna",
            both: "snp-chip snp-both",
            yfull: "snp-chip snp-yfull"
        };

        return (
            <button
                key={snp}
                onClick={() => onSearch?.(snp)}
                className={`${baseClasses} ${colorClasses[type]}`}
            >
                {snp}
            </button>
        );
    };

    if (!ftdnaVariants.length && !yfullVariants.length) {
        return null;
    }

    return (
        <div className="mb-6">
            <button
                className="flex items-center justify-between w-full text-left mb-3"
                onClick={() => setIsExpanded(!isExpanded)}
            >
                <div className="flex items-center gap-2">
                    <GitCompare className="w-5 h-5 text-purple-600" />
                    <span className="section-header" style={{ marginBottom: 0 }}>SNP Comparison</span>
                </div>
                <div className="flex items-center gap-3">
                    <div className="flex gap-1.5 text-xs">
                        <span className="px-2 py-0.5 bg-blue-100 text-blue-700 rounded-full">
                            {comparison.onlyFtdna.length} FTDNA
                        </span>
                        <span className="px-2 py-0.5 bg-purple-100 text-purple-700 rounded-full">
                            {comparison.both.length} Both
                        </span>
                        <span className="px-2 py-0.5 bg-emerald-100 text-emerald-700 rounded-full">
                            {comparison.onlyYfull.length} YFull
                        </span>
                    </div>
                    {isExpanded ? (
                        <ChevronUp className="w-5 h-5" />
                    ) : (
                        <ChevronDown className="w-5 h-5" />
                    )}
                </div>
            </button>

            {isExpanded && (
                <div className="glass-card rounded-xl p-4">
                    {/* Tabs */}
                    <div className="flex gap-2 mb-4 flex-wrap">
                        {tabs.map(tab => (
                            <button
                                key={tab.id}
                                onClick={() => setActiveTab(tab.id)}
                                className={`px-3 py-1.5 rounded-lg text-sm font-medium transition-all ${activeTab === tab.id
                                    ? tab.color === 'blue' ? 'bg-blue-500 text-white'
                                        : tab.color === 'purple' ? 'bg-purple-500 text-white'
                                            : tab.color === 'emerald' ? 'bg-emerald-500 text-white'
                                                : 'bg-gray-800 text-white'
                                    : 'bg-gray-100 text-gray-600 hover:bg-gray-200'
                                    }`}
                            >
                                {tab.label} ({tab.count})
                            </button>
                        ))}
                    </div>

                    {/* SNP Grid */}
                    <div className="flex flex-wrap gap-2 max-h-64 overflow-y-auto">
                        {/* Only FTDNA */}
                        {(activeTab === 'all' || activeTab === 'ftdna') &&
                            comparison.onlyFtdna.map(snp => renderSNPChip(snp, 'ftdna'))}

                        {/* Both */}
                        {(activeTab === 'all' || activeTab === 'both') &&
                            comparison.both.map(item => renderSNPChip(item.ftdna, 'both'))}

                        {/* Only YFull */}
                        {(activeTab === 'all' || activeTab === 'yfull') &&
                            comparison.onlyYfull.map(snp => renderSNPChip(snp, 'yfull'))}
                    </div>

                    {/* Empty state */}
                    {activeTab !== 'all' && (
                        (activeTab === 'ftdna' && comparison.onlyFtdna.length === 0) ||
                        (activeTab === 'both' && comparison.both.length === 0) ||
                        (activeTab === 'yfull' && comparison.onlyYfull.length === 0)
                    ) && (
                            <p className="text-gray-400 text-sm italic">No SNPs in this category</p>
                        )}

                    {/* Legend */}
                    <div className="mt-4 pt-3 border-t border-gray-200 flex gap-4 text-xs text-gray-500">
                        <div className="flex items-center gap-1.5">
                            <span className="w-3 h-3 rounded bg-blue-500"></span>
                            <span>FTDNA only</span>
                        </div>
                        <div className="flex items-center gap-1.5">
                            <span className="w-3 h-3 rounded bg-purple-500"></span>
                            <span>Both sources</span>
                        </div>
                        <div className="flex items-center gap-1.5">
                            <span className="w-3 h-3 rounded bg-emerald-500"></span>
                            <span>YFull only</span>
                        </div>
                    </div>
                </div>
            )}
        </div>
    );
};

export default SNPComparison;
