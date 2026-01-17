import React from 'react';
import { ChevronUp, ExternalLink, GitBranch, Clock, Users, Info, MapPin } from 'lucide-react';

/**
 * ContextPanel - Shows contextual information about the current haplogroup
 * Separated into FTDNA and YFull sections for clarity
 */
const ContextPanel = ({ result, onSearch }) => {
    if (!result) {
        return (
            <div className="context-panel context-panel-empty">
                <div className="context-panel-header">
                    <Info className="w-5 h-5" />
                    <span>Tree Explorer</span>
                </div>
                <div className="context-panel-body">
                    <p className="text-gray-500 text-sm text-center py-8">
                        Search for a haplogroup to see details
                    </p>
                </div>
            </div>
        );
    }

    const ftdna = result.ftdnaDetails;
    const yfull = result.yfullDetails;

    // Get parent from FTDNA path
    const getFtdnaParent = () => {
        const path = ftdna?.path?.nodes;
        if (path && path.length > 1) {
            return path[path.length - 2];
        }
        return null;
    };

    // Get parent from YFull path  
    const getYfullParent = () => {
        const path = yfull?.path?.nodes;
        if (path && path.length > 1) {
            return path[path.length - 2];
        }
        return null;
    };

    // Get child branches from FTDNA (all children, with sub-branch info)
    const getFtdnaChildren = () => {
        const treeData = ftdna?.treeData;
        if (treeData?.children) {
            return treeData.children.map(child => ({
                name: child.name,
                subCount: child.children?.length || 0,
                kitCount: child.kitCount || child.kitsCount || 0
            }));
        }
        return [];
    };

    // Get child branches from YFull (all children, with sub-branch info)
    const getYfullChildren = () => {
        // YFull can have children directly or in treeData
        const children = yfull?.children || yfull?.treeData?.children;
        if (children) {
            return children.map(child => ({
                name: child.name || child.id,
                subCount: child.children?.length || 0,
                tmrca: child.tmrca
            }));
        }
        return [];
    };

    const ftdnaParent = getFtdnaParent();
    const yfullParent = getYfullParent();
    const ftdnaChildren = getFtdnaChildren();
    const yfullChildren = getYfullChildren();

    // FTDNA Statistics
    const kits = ftdna?.statistics?.kitCount || ftdna?.statistics?.count;
    const subBranches = ftdna?.treeData?.children?.length;
    const ftdnaPathLength = ftdna?.path?.nodes?.length || 0;

    // YFull Statistics
    const formed = yfull?.statistics?.formed || yfull?.statistics?.formedYBP;
    const tmrca = yfull?.statistics?.tmrca || yfull?.statistics?.tmrcaYBP;
    const yfullPathLength = yfull?.path?.nodes?.length || 0;

    return (
        <div className="context-panel">
            <div className="context-panel-header">
                <MapPin className="w-5 h-5" />
                <span>Tree Explorer</span>
            </div>

            <div className="context-panel-body">
                {/* FTDNA Section */}
                {ftdna && (
                    <div className="context-source-section context-source-ftdna">
                        <div className="context-source-header">
                            <span className="context-source-badge ftdna">FTDNA</span>
                            {ftdna.url && (
                                <a
                                    href={ftdna.url}
                                    target="_blank"
                                    rel="noopener noreferrer"
                                    className="context-source-link"
                                >
                                    <ExternalLink className="w-3.5 h-3.5" />
                                </a>
                            )}
                        </div>

                        {/* FTDNA Navigation */}
                        {ftdnaParent && (
                            <button
                                className="context-parent-link"
                                onClick={() => onSearch(ftdnaParent.name)}
                            >
                                <ChevronUp className="w-4 h-4" />
                                {ftdnaParent.name}
                            </button>
                        )}

                        {/* FTDNA Stats */}
                        <div className="context-source-stats">
                            {kits && (
                                <div className="context-mini-stat">
                                    <Users className="w-3.5 h-3.5" />
                                    <span>{kits} kits</span>
                                </div>
                            )}
                            {subBranches && (
                                <div className="context-mini-stat">
                                    <GitBranch className="w-3.5 h-3.5" />
                                    <span>{subBranches} branches</span>
                                </div>
                            )}
                        </div>

                        {/* FTDNA Child Branches */}
                        {ftdnaChildren.length > 0 && (
                            <div className="context-children-grid">
                                {ftdnaChildren.map((child, idx) => (
                                    <button
                                        key={idx}
                                        className="context-child-row"
                                        onClick={() => onSearch(child.name)}
                                    >
                                        <span className="context-child-name">{child.name}</span>
                                        <div className="context-child-meta">
                                            {child.kitCount > 0 && (
                                                <span className="context-child-kits">
                                                    {child.kitCount}
                                                </span>
                                            )}
                                            {child.subCount > 0 && (
                                                <span className="context-child-badge ftdna">
                                                    +{child.subCount}
                                                </span>
                                            )}
                                        </div>
                                    </button>
                                ))}
                            </div>
                        )}
                    </div>
                )}

                {/* YFull Section */}
                {yfull && (
                    <div className="context-source-section context-source-yfull">
                        <div className="context-source-header">
                            <span className="context-source-badge yfull">YFull</span>
                            {yfull.url && (
                                <a
                                    href={yfull.url}
                                    target="_blank"
                                    rel="noopener noreferrer"
                                    className="context-source-link"
                                >
                                    <ExternalLink className="w-3.5 h-3.5" />
                                </a>
                            )}
                        </div>

                        {/* YFull Navigation */}
                        {yfullParent && (
                            <button
                                className="context-parent-link"
                                onClick={() => onSearch(yfullParent.name)}
                            >
                                <ChevronUp className="w-4 h-4" />
                                {yfullParent.name}
                            </button>
                        )}

                        {/* YFull Age Estimates */}
                        <div className="context-source-stats">
                            {formed && (
                                <div className="context-mini-stat context-age-formed">
                                    <Clock className="w-3.5 h-3.5" />
                                    <span>Formed: {formed} ybp</span>
                                </div>
                            )}
                            {tmrca && (
                                <div className="context-mini-stat context-age-tmrca">
                                    <Clock className="w-3.5 h-3.5" />
                                    <span>TMRCA: {tmrca} ybp</span>
                                </div>
                            )}
                        </div>

                        {/* YFull Child Branches */}
                        {yfullChildren.length > 0 && (
                            <div className="context-children-grid">
                                {yfullChildren.map((child, idx) => (
                                    <button
                                        key={idx}
                                        className="context-child-row yfull"
                                        onClick={() => onSearch(child.name)}
                                    >
                                        <span className="context-child-name">{child.name}</span>
                                        <div className="context-child-meta">
                                            {child.tmrca && (
                                                <span className="context-child-tmrca">
                                                    {child.tmrca}
                                                </span>
                                            )}
                                            {child.subCount > 0 && (
                                                <span className="context-child-badge yfull">
                                                    +{child.subCount}
                                                </span>
                                            )}
                                        </div>
                                    </button>
                                ))}
                            </div>
                        )}
                    </div>
                )}

                {/* ISOGG Link */}
                <div className="context-isogg-link">
                    <a
                        href="https://isogg.org/tree/index.html"
                        target="_blank"
                        rel="noopener noreferrer"
                        className="context-link context-link-isogg"
                    >
                        ISOGG Tree <ExternalLink className="w-3.5 h-3.5" />
                    </a>
                </div>
            </div>
        </div>
    );
};

export default ContextPanel;           