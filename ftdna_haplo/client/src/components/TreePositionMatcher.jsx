import React, { useMemo, useState } from 'react';
import { ChevronDown, ChevronUp, GitMerge, ArrowRight } from 'lucide-react';

/**
 * TreePositionMatcher - Visualizes cross-tree positioning between FTDNA and YFull paths
 * Shows matching nodes between both trees with connecting indicators
 */
const TreePositionMatcher = ({ ftdnaPath, yfullPath, onSearch }) => {
    const [isExpanded, setIsExpanded] = useState(false);
    const [showAllNodes, setShowAllNodes] = useState(false);

    // Extract SNP from node name (e.g., "I-CTS2257" → "CTS2257")
    const extractSNP = (nodeName) => {
        if (!nodeName) return null;
        const parts = nodeName.split('-');
        return parts.length > 1 ? parts.slice(1).join('-').toUpperCase() : null;
    };

    // Compare paths and find matching nodes
    const comparison = useMemo(() => {
        const ftdnaNodes = ftdnaPath?.nodes || [];
        const yfullNodes = yfullPath?.nodes || [];

        // Create maps of SNP → node for each tree
        const ftdnaMap = new Map();
        const yfullMap = new Map();

        ftdnaNodes.forEach((node, index) => {
            const snp = extractSNP(node.name);
            if (snp) {
                ftdnaMap.set(snp, { ...node, index });
            }
        });

        yfullNodes.forEach((node, index) => {
            const snp = extractSNP(node.name);
            if (snp) {
                yfullMap.set(snp, { ...node, index });
            }
        });

        // Find shared SNPs
        const sharedSNPs = [];
        ftdnaMap.forEach((ftdnaNode, snp) => {
            if (yfullMap.has(snp)) {
                sharedSNPs.push({
                    snp,
                    ftdna: ftdnaNode,
                    yfull: yfullMap.get(snp)
                });
            }
        });

        // Sort by position in FTDNA path
        sharedSNPs.sort((a, b) => a.ftdna.index - b.ftdna.index);

        return {
            ftdnaNodes,
            yfullNodes,
            sharedSNPs,
            ftdnaOnlyCount: ftdnaMap.size - sharedSNPs.length,
            yfullOnlyCount: yfullMap.size - sharedSNPs.length
        };
    }, [ftdnaPath, yfullPath]);

    // Determine which nodes to show in compact view
    const getVisibleNodes = (nodes, sharedSNPs, maxNodes = 8) => {
        if (showAllNodes || nodes.length <= maxNodes) return nodes;

        // Always show first 2, last 2, and some shared nodes
        const sharedSet = new Set(sharedSNPs.map(s => extractSNP(s.ftdna.name)).concat(
            sharedSNPs.map(s => extractSNP(s.yfull.name))
        ));

        const visible = [];
        const indices = new Set();

        // First 2
        indices.add(0);
        if (nodes.length > 1) indices.add(1);

        // Last 2
        if (nodes.length > 2) indices.add(nodes.length - 1);
        if (nodes.length > 3) indices.add(nodes.length - 2);

        // Some shared nodes
        nodes.forEach((node, i) => {
            const snp = extractSNP(node.name);
            if (snp && sharedSet.has(snp)) {
                indices.add(i);
            }
        });

        // Build result with ellipsis markers
        let lastIdx = -1;
        [...indices].sort((a, b) => a - b).forEach(i => {
            if (lastIdx >= 0 && i - lastIdx > 1) {
                visible.push({ isEllipsis: true, count: i - lastIdx - 1 });
            }
            visible.push({ ...nodes[i], originalIndex: i });
            lastIdx = i;
        });

        return visible;
    };

    const renderNode = (node, source, sharedSNPs) => {
        if (node.isEllipsis) {
            return (
                <div key={`ellipsis-${node.count}`} className="text-xs text-gray-400 py-1 pl-4">
                    ... {node.count} more ...
                </div>
            );
        }

        const snp = extractSNP(node.name);
        const isShared = snp && sharedSNPs.some(s =>
            extractSNP(s.ftdna.name) === snp || extractSNP(s.yfull.name) === snp
        );

        const colorClass = isShared
            ? 'tree-node-shared'
            : source === 'ftdna'
                ? 'tree-node-ftdna'
                : 'tree-node-yfull';

        return (
            <div
                key={node.id || node.name}
                className={`tree-node ${colorClass}`}
                onClick={() => onSearch?.(node.name)}
            >
                <span className="font-medium">{node.name}</span>
                {isShared && (
                    <span className="tree-node-match-indicator" title="Matches in both trees">
                        ✓
                    </span>
                )}
            </div>
        );
    };

    if (!ftdnaPath?.nodes?.length && !yfullPath?.nodes?.length) {
        return null;
    }

    const { sharedSNPs, ftdnaOnlyCount, yfullOnlyCount } = comparison;

    return (
        <div className="mb-6">
            <button
                className="flex items-center justify-between w-full text-left mb-3"
                onClick={() => setIsExpanded(!isExpanded)}
            >
                <div className="flex items-center gap-2">
                    <GitMerge className="w-5 h-5 text-purple-600" />
                    <span className="section-header" style={{ marginBottom: 0 }}>Cross-Tree Matching</span>
                </div>
                <div className="flex items-center gap-3">
                    <div className="flex gap-1.5 text-xs">
                        <span className="px-2 py-0.5 bg-purple-100 text-purple-700 rounded-full">
                            {sharedSNPs.length} matched
                        </span>
                        <span className="px-2 py-0.5 bg-blue-100 text-blue-700 rounded-full">
                            {ftdnaOnlyCount} FTDNA
                        </span>
                        <span className="px-2 py-0.5 bg-emerald-100 text-emerald-700 rounded-full">
                            {yfullOnlyCount} YFull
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
                    {/* Header row */}
                    <div className="flex justify-between items-center mb-4">
                        <div className="flex gap-4">
                            <span className="badge badge-ftdna">FTDNA Path</span>
                            <div className="flex items-center gap-1 text-gray-400 text-sm">
                                <ArrowRight className="w-4 h-4" />
                                <span>{sharedSNPs.length} shared SNPs</span>
                                <ArrowRight className="w-4 h-4" />
                            </div>
                            <span className="badge badge-yfull">YFull Path</span>
                        </div>
                        <button
                            onClick={() => setShowAllNodes(!showAllNodes)}
                            className="text-xs text-gray-500 hover:text-gray-700 transition-colors"
                        >
                            {showAllNodes ? 'Show less' : 'Show all nodes'}
                        </button>
                    </div>

                    {/* Two-column path display */}
                    <div className="grid grid-cols-2 gap-6">
                        {/* FTDNA Column */}
                        <div className="tree-path-column card-ftdna rounded-lg p-3">
                            <div className="text-xs font-semibold text-blue-700 mb-2">
                                {comparison.ftdnaNodes.length} nodes
                            </div>
                            <div className="space-y-1">
                                {getVisibleNodes(comparison.ftdnaNodes, sharedSNPs).map(node =>
                                    renderNode(node, 'ftdna', sharedSNPs)
                                )}
                            </div>
                        </div>

                        {/* YFull Column */}
                        <div className="tree-path-column card-yfull rounded-lg p-3">
                            <div className="text-xs font-semibold text-emerald-700 mb-2">
                                {comparison.yfullNodes.length} nodes
                            </div>
                            <div className="space-y-1">
                                {getVisibleNodes(comparison.yfullNodes, sharedSNPs).map(node =>
                                    renderNode(node, 'yfull', sharedSNPs)
                                )}
                            </div>
                        </div>
                    </div>

                    {/* Matched SNPs summary */}
                    {sharedSNPs.length > 0 && (
                        <div className="mt-4 pt-3 border-t border-gray-200">
                            <div className="text-xs font-semibold text-gray-600 mb-2">
                                Matched SNPs ({sharedSNPs.length})
                            </div>
                            <div className="flex flex-wrap gap-1.5">
                                {sharedSNPs.slice(0, 20).map(match => (
                                    <button
                                        key={match.snp}
                                        onClick={() => onSearch?.(match.ftdna.name)}
                                        className="snp-chip snp-both"
                                    >
                                        {match.snp}
                                    </button>
                                ))}
                                {sharedSNPs.length > 20 && (
                                    <span className="text-xs text-gray-400">
                                        +{sharedSNPs.length - 20} more
                                    </span>
                                )}
                            </div>
                        </div>
                    )}

                    {/* Legend */}
                    <div className="mt-3 pt-2 border-t border-gray-200 flex gap-4 text-xs text-gray-500">
                        <div className="flex items-center gap-1.5">
                            <span className="w-3 h-3 rounded bg-purple-500"></span>
                            <span>Matched in both</span>
                        </div>
                        <div className="flex items-center gap-1.5">
                            <span className="w-3 h-3 rounded bg-blue-500"></span>
                            <span>FTDNA only</span>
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

export default TreePositionMatcher;
