import React, { useState } from 'react';
import { ChevronDown, ChevronRight, GitBranch, Search, Users, Clock } from 'lucide-react';

/**
 * SubtreeExplorer - Visualizes nested branch structure for FTDNA and YFull trees
 * Dual-panel layout with expandable tree nodes
 */

// Recursive TreeNode component
const TreeNode = ({ node, source, level = 0, expandedNodes, toggleNode, onSearch }) => {
    if (!node) return null;

    const nodeKey = `${source}-${node.id || node.name}-${level}`;
    const isExpanded = expandedNodes.has(nodeKey);
    const hasChildren = node.children && node.children.length > 0;

    const isFtdna = source === 'ftdna';
    const nodeClass = isFtdna ? 'subtree-node-ftdna' : 'subtree-node-yfull';

    return (
        <div className="subtree-node-wrapper">
            <div
                className={`subtree-node ${nodeClass} ${hasChildren ? 'has-children' : ''}`}
                style={{ marginLeft: level > 0 ? '20px' : '0' }}
            >
                {/* Expand/Collapse button */}
                <button
                    className="subtree-expand-btn"
                    onClick={() => hasChildren && toggleNode(nodeKey)}
                    disabled={!hasChildren}
                >
                    {hasChildren ? (
                        isExpanded ? <ChevronDown className="w-4 h-4" /> : <ChevronRight className="w-4 h-4" />
                    ) : (
                        <span className="w-4 h-4 inline-block" />
                    )}
                </button>

                {/* Node name - clickable for search */}
                <button
                    className="subtree-node-name"
                    onClick={() => onSearch?.(node.name)}
                    title={`Search for ${node.name}`}
                >
                    {node.name}
                </button>

                {/* Badges */}
                <div className="subtree-badges">
                    {isFtdna && node.kitCount != null && (
                        <span className="subtree-badge subtree-badge-kits">
                            <Users className="w-3 h-3" />
                            {node.kitCount}
                        </span>
                    )}
                    {!isFtdna && node.tmrca != null && (
                        <span className="subtree-badge subtree-badge-tmrca">
                            <Clock className="w-3 h-3" />
                            {node.tmrca} ybp
                        </span>
                    )}
                    {hasChildren && (
                        <span className="subtree-badge subtree-badge-children">
                            {node.children.length}
                        </span>
                    )}
                </div>

                {/* Search icon on hover */}
                <Search className="subtree-search-icon w-3.5 h-3.5" />
            </div>

            {/* Children - with connecting line */}
            {isExpanded && hasChildren && (
                <div className="subtree-children">
                    {node.children.map((child, idx) => (
                        <TreeNode
                            key={child.id || `${child.name}-${idx}`}
                            node={child}
                            source={source}
                            level={level + 1}
                            expandedNodes={expandedNodes}
                            toggleNode={toggleNode}
                            onSearch={onSearch}
                        />
                    ))}
                </div>
            )}
        </div>
    );
};

// Single tree panel
const TreePanel = ({ title, data, source, expandedNodes, toggleNode, onSearch, onExpandAll, onCollapseAll }) => {
    const isFtdna = source === 'ftdna';
    const panelClass = isFtdna ? 'subtree-panel-ftdna' : 'subtree-panel-yfull';
    const childCount = data?.children?.length || 0;

    return (
        <div className={`subtree-panel ${panelClass}`}>
            <div className="subtree-panel-header">
                <div className="subtree-panel-title">
                    <span>{title}</span>
                    <span className={`subtree-source-badge ${isFtdna ? 'badge-ftdna' : 'badge-yfull'}`}>
                        {source.toUpperCase()}
                    </span>
                </div>
                <div className="subtree-panel-actions">
                    <button
                        className="subtree-action-btn"
                        onClick={onExpandAll}
                        title="Expand all"
                    >
                        Expand
                    </button>
                    <button
                        className="subtree-action-btn"
                        onClick={onCollapseAll}
                        title="Collapse all"
                    >
                        Collapse
                    </button>
                </div>
            </div>

            <div className="subtree-panel-body">
                {data ? (
                    <>
                        <TreeNode
                            node={data}
                            source={source}
                            expandedNodes={expandedNodes}
                            toggleNode={toggleNode}
                            onSearch={onSearch}
                        />
                        {childCount === 0 && (
                            <div className="subtree-empty">
                                No sub-branches found
                            </div>
                        )}
                    </>
                ) : (
                    <div className="subtree-empty">
                        No tree data available
                    </div>
                )}
            </div>
        </div>
    );
};

// Main SubtreeExplorer component
const SubtreeExplorer = ({ ftdnaTree, yfullTree, onSearch }) => {
    const [isExpanded, setIsExpanded] = useState(false);
    const [expandedNodes, setExpandedNodes] = useState(new Set());

    const toggleNode = (nodeKey) => {
        const newExpanded = new Set(expandedNodes);
        if (newExpanded.has(nodeKey)) {
            newExpanded.delete(nodeKey);
        } else {
            newExpanded.add(nodeKey);
        }
        setExpandedNodes(newExpanded);
    };

    const collectAllNodeKeys = (node, source, level = 0, keys = new Set()) => {
        if (!node) return keys;
        const nodeKey = `${source}-${node.id || node.name}-${level}`;
        keys.add(nodeKey);
        if (node.children) {
            node.children.forEach((child, idx) => {
                collectAllNodeKeys(child, source, level + 1, keys);
            });
        }
        return keys;
    };

    const expandAll = (source) => {
        const tree = source === 'ftdna' ? ftdnaTree : yfullTree;
        const allKeys = collectAllNodeKeys(tree, source);
        setExpandedNodes(prev => new Set([...prev, ...allKeys]));
    };

    const collapseAll = (source) => {
        const tree = source === 'ftdna' ? ftdnaTree : yfullTree;
        const keysToRemove = collectAllNodeKeys(tree, source);
        setExpandedNodes(prev => {
            const newSet = new Set(prev);
            keysToRemove.forEach(k => newSet.delete(k));
            return newSet;
        });
    };

    // Don't render if no tree data
    if (!ftdnaTree && !yfullTree) {
        return null;
    }

    const ftdnaChildCount = ftdnaTree?.children?.length || 0;
    const yfullChildCount = yfullTree?.children?.length || 0;

    return (
        <div className="subtree-explorer mb-6">
            {/* Header */}
            <button
                className="subtree-header"
                onClick={() => setIsExpanded(!isExpanded)}
            >
                <div className="flex items-center gap-2">
                    <GitBranch className="w-5 h-5 text-purple-600" />
                    <span className="section-header" style={{ marginBottom: 0 }}>Subtree Explorer</span>
                </div>
                <div className="flex items-center gap-3">
                    <div className="flex gap-1.5 text-xs">
                        <span className="px-2 py-0.5 bg-blue-100 text-blue-700 rounded-full">
                            FTDNA: {ftdnaChildCount}
                        </span>
                        <span className="px-2 py-0.5 bg-emerald-100 text-emerald-700 rounded-full">
                            YFull: {yfullChildCount}
                        </span>
                    </div>
                    {isExpanded ? (
                        <ChevronDown className="w-5 h-5" />
                    ) : (
                        <ChevronRight className="w-5 h-5" />
                    )}
                </div>
            </button>

            {/* Content */}
            {isExpanded && (
                <div className="subtree-content">
                    <div className="subtree-panels">
                        {/* FTDNA Panel */}
                        <TreePanel
                            title="FTDNA Tree"
                            data={ftdnaTree}
                            source="ftdna"
                            expandedNodes={expandedNodes}
                            toggleNode={toggleNode}
                            onSearch={onSearch}
                            onExpandAll={() => expandAll('ftdna')}
                            onCollapseAll={() => collapseAll('ftdna')}
                        />

                        {/* YFull Panel */}
                        <TreePanel
                            title="YFull Tree"
                            data={yfullTree}
                            source="yfull"
                            expandedNodes={expandedNodes}
                            toggleNode={toggleNode}
                            onSearch={onSearch}
                            onExpandAll={() => expandAll('yfull')}
                            onCollapseAll={() => collapseAll('yfull')}
                        />
                    </div>
                </div>
            )}
        </div>
    );
};

export default SubtreeExplorer;
