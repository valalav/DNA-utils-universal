import React from 'react';
import HaploViewer from './components/HaploViewer';

// DNA Helix SVG Component
const DNAHelix = () => (
    <svg className="w-10 h-10 dna-icon" viewBox="0 0 100 100" fill="none" xmlns="http://www.w3.org/2000/svg">
        <defs>
            <linearGradient id="dnaGradient" x1="0%" y1="0%" x2="100%" y2="100%">
                <stop offset="0%" stopColor="#60a5fa" />
                <stop offset="50%" stopColor="#a78bfa" />
                <stop offset="100%" stopColor="#34d399" />
            </linearGradient>
        </defs>
        <path d="M30 15 Q50 30 70 15 Q90 0 70 -15" stroke="url(#dnaGradient)" strokeWidth="4" fill="none" transform="translate(0, 25)" />
        <path d="M70 35 Q50 50 30 35 Q10 20 30 5" stroke="url(#dnaGradient)" strokeWidth="4" fill="none" transform="translate(0, 25)" />
        <path d="M30 55 Q50 70 70 55 Q90 40 70 25" stroke="url(#dnaGradient)" strokeWidth="4" fill="none" transform="translate(0, 25)" />
        <circle cx="30" cy="40" r="4" fill="#60a5fa" />
        <circle cx="70" cy="40" r="4" fill="#34d399" />
        <circle cx="30" cy="60" r="4" fill="#a78bfa" />
        <circle cx="70" cy="60" r="4" fill="#60a5fa" />
        <circle cx="30" cy="80" r="4" fill="#34d399" />
        <circle cx="70" cy="80" r="4" fill="#a78bfa" />
        <line x1="30" y1="40" x2="70" y2="40" stroke="rgba(255,255,255,0.3)" strokeWidth="2" />
        <line x1="30" y1="60" x2="70" y2="60" stroke="rgba(255,255,255,0.3)" strokeWidth="2" />
        <line x1="30" y1="80" x2="70" y2="80" stroke="rgba(255,255,255,0.3)" strokeWidth="2" />
    </svg>
);

function App() {
    return (
        <div className="min-h-screen bg-gradient-to-br from-slate-50 via-blue-50 to-emerald-50">
            {/* Gradient Header */}
            <header className="gradient-header shadow-lg">
                <div className="max-w-[1800px] mx-auto px-6 py-5">
                    <div className="flex justify-between items-center">
                        <div className="flex items-center gap-4">
                            <DNAHelix />
                            <div>
                                <h1 className="text-2xl font-bold text-white tracking-tight">
                                    FTDNA Haplogroup Explorer
                                </h1>
                                <p className="text-blue-200 text-sm mt-0.5">
                                    Integrated Y-DNA Haplogroup Database
                                </p>
                            </div>
                        </div>
                        <div className="flex items-center gap-3">
                            <span className="badge badge-ftdna">FTDNA</span>
                            <span className="text-white/40">+</span>
                            <span className="badge badge-yfull">YFull</span>
                        </div>
                    </div>
                </div>
            </header>

            {/* Main Content */}
            <main className="max-w-[1800px] mx-auto px-6 py-8">
                <HaploViewer />
            </main>

            {/* Footer */}
            <footer className="bg-white/80 backdrop-blur border-t border-gray-200/50 mt-auto">
                <div className="max-w-[1800px] mx-auto px-6 py-4">
                    <div className="flex justify-between items-center text-sm text-gray-500">
                        <span>Haplogroup Data Explorer</span>
                        <div className="flex items-center gap-4">
                            <a href="https://discover.familytreedna.com" target="_blank" rel="noopener noreferrer"
                                className="hover:text-blue-600 transition-colors">
                                FTDNA
                            </a>
                            <a href="https://www.yfull.com" target="_blank" rel="noopener noreferrer"
                                className="hover:text-emerald-600 transition-colors">
                                YFull
                            </a>
                        </div>
                    </div>
                </div>
            </footer>
        </div>
    );
}

export default App;