import { API_ENDPOINTS, apiRequest } from '../../config/api';
import React, { useState, useEffect, useMemo } from 'react';
import { Line } from 'react-chartjs-2';
import {
  Chart as ChartJS, CategoryScale, LinearScale, PointElement, LineElement, Title,
  Tooltip, Legend, Filler,
} from 'chart.js';
import { formatCurrency } from './format';

// --- REGISTER CHARTJS COMPONENTS ---
ChartJS.register(
  CategoryScale, LinearScale, PointElement, LineElement, Title, Tooltip,
  Legend, Filler
);

// --- ROBUST PORTFOLIO GRAPH COMPONENT ---
const portfolioTimeFrames = [
    { label: '1D', value: '1d' },
    { label: '1W', value: '1w' },
    { label: '1M', value: '1m' },
    { label: '3M', value: '3m' },
    { label: 'YTD', value: 'ytd' },
    { label: '1Y', value: '1y' },
];

const PortfolioGrowthChart = ({ totalValue }) => {
    const [history, setHistory] = useState(null);
    const [activePeriod, setActivePeriod] = useState('1m');
    const isDarkMode = typeof document !== 'undefined' && document.documentElement.classList.contains('dark');
    const chartTextColor = isDarkMode ? '#CBD5E1' : '#64748B';
    const chartGridColor = isDarkMode ? 'rgba(148, 163, 184, 0.18)' : 'rgba(148, 163, 184, 0.14)';
    const tooltipBackground = isDarkMode ? '#020617' : 'rgba(15, 23, 42, 0.9)';

    useEffect(() => {
        let current = true;
        setHistory(null);
        async function fetchData() {
            try {
                const data = await apiRequest(API_ENDPOINTS.PORTFOLIO_HISTORY(activePeriod));
                if (!current) return;
                if (data.error || !Array.isArray(data.dates) || data.dates.length !== data.values?.length) {
                    setHistory({ error: 'Portfolio history is unavailable.' });
                } else {
                    setHistory(data.dates.length ? data : { error: 'No trades in this period.' });
                }
            } catch {
                if (current) setHistory({ error: 'Portfolio history is unavailable.' });
            }
        }
        fetchData();
        return () => { current = false; };
    }, [activePeriod, totalValue]);

    const chartConfig = useMemo(() => {
        if (!history?.dates) return null;
        // The server returns calendar dates, including the two endpoints of 1D.
        const labels = history.dates.map(d => new Date(d).toLocaleDateString([], {
            month: 'short', day: 'numeric', timeZone: 'UTC',
        }));

        const data = {
            labels: labels,
            datasets: [{
                label: 'Portfolio Value',
                data: history.values,
                borderColor: '#16a34a',
                borderWidth: 2,
                tension: 0.3,
                pointRadius: labels.length <= 2 ? 3 : 0,
                pointHoverRadius: 6,
                pointBackgroundColor: '#16a34a',
                pointBorderColor: '#ffffff',
                pointBorderWidth: 2,
                fill: {
                    target: 'origin',
                    above: 'rgba(22, 163, 74, 0.1)',
                }
            }]
        };

        const options = {
            responsive: true,
            maintainAspectRatio: false,
            plugins: {
                legend: { display: false },
                tooltip: {
                    mode: 'index',
                    intersect: false,
                    backgroundColor: tooltipBackground,
                    titleColor: '#f8fafc',
                    bodyColor: '#f8fafc',
                    padding: 12,
                    cornerRadius: 8,
                    displayColors: false,
                    callbacks: { label: (ctx) => formatCurrency(ctx.parsed.y) }
                }
            },
            scales: {
                x: { grid: { display: false }, ticks: { maxTicksLimit: 6, color: chartTextColor, font: { size: 10, weight: 'bold' } } },
                y: { position: 'right', grid: { color: chartGridColor }, ticks: { color: chartTextColor, font: { size: 10 }, callback: (val) => '$' + val.toLocaleString() } }
            },
            interaction: { intersect: false, mode: 'index' },
        };

        return { data, options };
    }, [chartGridColor, chartTextColor, history, tooltipBackground]);

    const startVal = history?.values?.[0] ?? 0;
    const endVal = history?.values?.at(-1) ?? 0;
    const valChange = endVal - startVal;
    const pctChange = startVal !== 0 ? (valChange / startVal) * 100 : 0;
    const isPositive = valChange >= 0;

    return (
        <div className="ui-panel p-6">
            {/* Header */}
            <div className="flex flex-col sm:flex-row justify-between items-start sm:items-center mb-6 gap-4">
                <div>
                    <p className="ui-section-label mb-2">Performance</p>
                    <h2 className="text-lg font-semibold text-mm-text-primary">Portfolio Performance</h2>
                    {history?.estimated_tickers?.length > 0 && (
                        <p className="text-sm text-mm-text-secondary">
                            Missing quotes use average cost for {history.estimated_tickers.join(', ')}.
                        </p>
                    )}
                </div>
                {/* Timeframe Selector */}
                <div className="flex rounded-control border border-mm-border bg-mm-surface-subtle p-1">
                    {portfolioTimeFrames.map((frame) => (
                        <button
                            key={frame.value}
                            onClick={() => setActivePeriod(frame.value)}
                            className={`px-3 py-1 text-[11px] font-semibold rounded-md transition-all ${
                                activePeriod === frame.value 
                                ? 'bg-mm-accent-primary text-white shadow-card' 
                                : 'text-mm-text-secondary hover:bg-mm-surface hover:text-mm-text-primary'
                            }`}
                        >
                            {frame.label}
                        </button>
                    ))}
                </div>
            </div>

            {!chartConfig ? (
                <p role="status" className="h-64 flex items-center justify-center text-mm-text-secondary">
                    {history?.error ?? 'Loading chart…'}
                </p>
            ) : (
                <>
                    <div className={`flex justify-between items-center px-4 py-2 rounded-control mb-3 ${isPositive ? 'bg-mm-positive/12 text-mm-positive' : 'bg-mm-negative/12 text-mm-negative'}`}>
                        <span className="text-xs font-semibold">
                            {chartConfig.data.labels[0]} – {chartConfig.data.labels.at(-1)}
                        </span>
                        <span className="text-xs font-semibold">
                            {isPositive ? '+' : ''}{formatCurrency(valChange)} ({pctChange.toFixed(2)}%)
                        </span>
                    </div>
                    <div className="h-72 w-full rounded-control border border-mm-border bg-mm-surface-subtle p-2">
                        <Line data={chartConfig.data} options={chartConfig.options} />
                    </div>
                </>
            )}
        </div>
    );
};

export default PortfolioGrowthChart;
