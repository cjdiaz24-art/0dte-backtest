// Global State
let allTrades = [];
let filteredTrades = [];
let equityCurveData = [];
let lastBacktestMetrics = null;
let currentPage = 1;
const rowsPerPage = 15;
let currentChartMode = 'capital'; // 'capital' or 'pct'

// Chart Instances
let equityChartInstance = null;
let distChartInstance = null;

// DOM Elements
const backtestForm = document.getElementById('backtestForm');
const startDateInput = document.getElementById('startDate');
const endDateInput = document.getElementById('endDate');
const btnRun = document.getElementById('btnRun');
const loaderContainer = document.getElementById('loaderContainer');
const emptyState = document.getElementById('emptyState');
const resultsLayout = document.getElementById('resultsLayout');
const dataRangeBadge = document.getElementById('dataRangeBadge');
const btnRefreshData = document.getElementById('btnRefreshData');
const refreshIcon = document.getElementById('refreshIcon');

// KPI Elements
const kpiReturn = document.getElementById('kpiReturn');
const kpiReturnDollar = document.getElementById('kpiReturnDollar');
const kpiWinRate = document.getElementById('kpiWinRate');
const kpiWinLossRatio = document.getElementById('kpiWinLossRatio');
const kpiProfitFactor = document.getElementById('kpiProfitFactor');
const kpiDrawdown = document.getElementById('kpiDrawdown');
const kpiSharpe = document.getElementById('kpiSharpe');
const kpiAvgTrade = document.getElementById('kpiAvgTrade');
const kpiAvgWinLoss = document.getElementById('kpiAvgWinLoss');

// Highlights Elements
const statTotalDays = document.getElementById('statTotalDays');
const statStartCap = document.getElementById('statStartCap');
const statEndCap = document.getElementById('statEndCap');
const statBestTrade = document.getElementById('statBestTrade');
const statWorstTrade = document.getElementById('statWorstTrade');
const statFlatTrades = document.getElementById('statFlatTrades');

// Chart Buttons
const btnChartCap = document.getElementById('btnChartCap');
const btnChartPct = document.getElementById('btnChartPct');

// Log Table Elements
const logTableBody = document.getElementById('logTableBody');
const logSearch = document.getElementById('logSearch');
const filterBtns = document.querySelectorAll('.filter-btn');
const btnExportCSV = document.getElementById('btnExportCSV');
const paginationInfo = document.getElementById('paginationInfo');
const pageNumbers = document.getElementById('pageNumbers');
const btnPrevPage = document.getElementById('btnPrevPage');
const btnNextPage = document.getElementById('btnNextPage');

// Position Sizing UI toggle
const sizingType = document.getElementById('sizingType');
const sizingValueLabel = document.getElementById('sizingValueLabel');
const sizingValueUnit = document.getElementById('sizingValueUnit');

// Formatters
const formatCurrency = (val) => {
    return new Intl.NumberFormat('en-US', {
        style: 'currency',
        currency: 'USD',
        minimumFractionDigits: 2,
        maximumFractionDigits: 2
    }).format(val);
};

const formatPercent = (val) => {
    return `${val >= 0 ? '+' : ''}${val.toFixed(2)}%`;
};

// Initial Setup on DOM Content Loaded / Ready
if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', initApp);
} else {
    initApp();
}

async function initApp() {
    await fetchDates();
    setupEventListeners();
}

// Setup Form Elements and Listeners
function setupEventListeners() {
    // Sizing mode changes
    sizingType.addEventListener('change', () => {
        if (sizingType.value === 'capital_pct') {
            sizingValueLabel.textContent = 'Allocation Percent';
            sizingValueUnit.textContent = '%';
            document.getElementById('sizingValue').value = 10;
        } else {
            sizingValueLabel.textContent = 'Contract Count';
            sizingValueUnit.textContent = 'contracts';
            document.getElementById('sizingValue').value = 1;
        }
    });

    // Form submission
    backtestForm.addEventListener('submit', async (e) => {
        e.preventDefault();
        await runBacktest();
    });

    // Underlying Symbol changes
    document.getElementById('underlyingSymbol').addEventListener('change', async () => {
        await fetchDates();
    });

    // Sync data button
    btnRefreshData.addEventListener('click', async () => {
        await refreshMarketData();
    });

    // Chart mode toggle
    btnChartCap.addEventListener('click', () => {
        if (currentChartMode !== 'capital') {
            currentChartMode = 'capital';
            btnChartCap.classList.add('btn-active');
            btnChartPct.classList.remove('btn-active');
            updateEquityChart();
        }
    });

    btnChartPct.addEventListener('click', () => {
        if (currentChartMode !== 'pct') {
            currentChartMode = 'pct';
            btnChartPct.classList.add('btn-active');
            btnChartCap.classList.remove('btn-active');
            updateEquityChart();
        }
    });

    // Search and filters
    logSearch.addEventListener('input', () => {
        currentPage = 1;
        applyFilters();
    });

    filterBtns.forEach(btn => {
        btn.addEventListener('click', () => {
            filterBtns.forEach(b => b.classList.remove('btn-active'));
            btn.classList.add('btn-active');
            currentPage = 1;
            applyFilters();
        });
    });

    // CSV Export
    btnExportCSV.addEventListener('click', exportToCSV);

    // Pagination
    btnPrevPage.addEventListener('click', () => {
        if (currentPage > 1) {
            currentPage--;
            renderTable();
        }
    });

    btnNextPage.addEventListener('click', () => {
        const totalPages = Math.ceil(filteredTrades.length / rowsPerPage);
        if (currentPage < totalPages) {
            currentPage++;
            renderTable();
        }
    });
}

// Fetch available date range
async function fetchDates() {
    try {
        const symbol = document.getElementById('underlyingSymbol').value;
        const res = await fetch(`/api/dates?symbol=${encodeURIComponent(symbol)}`);
        const data = await res.json();
        
        if (data.min_date && data.max_date) {
            startDateInput.min = data.min_date;
            startDateInput.max = data.max_date;
            endDateInput.min = data.min_date;
            endDateInput.max = data.max_date;
            
            // Default: End date is max_date, Start date is 3 years before or min_date
            endDateInput.value = data.max_date;
            
            const maxDateObj = new Date(data.max_date);
            maxDateObj.setFullYear(maxDateObj.getFullYear() - 3);
            const defaultStart = maxDateObj.toISOString().split('T')[0];
            startDateInput.value = defaultStart >= data.min_date ? defaultStart : data.min_date;
            
            // Format dates for display in badge
            const startFormatted = formatDateString(data.min_date);
            const endFormatted = formatDateString(data.max_date);
            dataRangeBadge.innerHTML = `<i class="fa-solid fa-database"></i> Database: ${startFormatted} to ${endFormatted}`;
        }
    } catch (e) {
        console.error('Error fetching dates:', e);
        dataRangeBadge.innerHTML = `<i class="fa-solid fa-triangle-exclamation"></i> Error loading database scope`;
    }
}

function formatDateString(dateStr) {
    const d = new Date(dateStr + 'T00:00:00');
    return d.toLocaleDateString('en-US', { month: 'short', year: 'numeric', day: 'numeric' });
}

// Sync / refresh market data
async function refreshMarketData() {
    const providerSelect = document.getElementById('dataProviderSelect');
    const provider = providerSelect ? providerSelect.value : 'yahoo';
    const providerName = provider === 'finnhub' ? 'Finnhub API' : 'Yahoo Finance';
    
    if (confirm(`Refreshing data will fetch fresh daily and hourly quotes from ${providerName}. This may take about 5-15 seconds. Continue?`)) {
        refreshIcon.classList.add('spinning');
        btnRefreshData.disabled = true;
        try {
            const res = await fetch(`/api/refresh-data?provider=${provider}`, { method: 'POST' });
            if (!res.ok) {
                const errorData = await res.json().catch(() => ({}));
                throw new Error(errorData.detail || 'Data sync failed');
            }
            
            const data = await res.json();
            alert(`Sync complete! Loaded ${data.total_days} total trading days using ${providerName}.`);
            await fetchDates();
        } catch (e) {
            alert('Error syncing data: ' + e.message);
        } finally {
            refreshIcon.classList.remove('spinning');
            btnRefreshData.disabled = false;
        }
    }
}

// Run Backtest API Call
async function runBacktest() {
    loaderContainer.classList.remove('hidden');
    emptyState.classList.add('hidden');
    resultsLayout.classList.add('hidden');
    
    // Construct body
    const body = {
        start_date: startDateInput.value,
        end_date: endDateInput.value,
        underlying_symbol: document.getElementById('underlyingSymbol').value,
        entry_time: document.getElementById('entryTime').value,
        exit_time: document.getElementById('exitTime').value,
        take_profit: parseFloat(document.getElementById('takeProfit').value),
        stop_loss: parseFloat(document.getElementById('stopLoss').value),
        short_delta: parseFloat(document.getElementById('shortDelta').value),
        wing_width: parseFloat(document.getElementById('wingWidth').value),
        slippage: parseFloat(document.getElementById('slippage').value),
        initial_capital: parseFloat(document.getElementById('initialCapital').value),
        position_sizing: sizingType.value,
        sizing_val: parseFloat(document.getElementById('sizingValue').value),
        volatility_multiplier: parseFloat(document.getElementById('volMultiplier').value),
        risk_free_rate: parseFloat(document.getElementById('riskFreeRate').value)
    };

    try {
        const response = await fetch('/api/backtest', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(body)
        });

        if (!response.ok) {
            const errorData = await response.json();
            throw new Error(errorData.detail || 'Failed to complete backtest.');
        }

        const data = await response.json();
        
        // Update table headers dynamically
        const formatTimeStr = (t) => {
            if (t === '10:00') return '10:00 AM';
            if (t === '12:00') return '12:00 PM';
            if (t === '14:00') return '02:00 PM';
            if (t === '15:00') return '03:00 PM';
            if (t === '15:30') return '03:30 PM';
            if (t === '16:00') return '04:00 PM';
            return t;
        };
        const symClean = body.underlying_symbol.replace('^', '');
        document.getElementById('thEntryPrice').textContent = `${symClean} @ ${formatTimeStr(body.entry_time)}`;
        document.getElementById('thExitPrice').textContent = `${symClean} @ ${formatTimeStr(body.exit_time)}`;
        document.getElementById('thVolIndex').textContent = body.underlying_symbol === '^NDX' ? 'VXN' : 'VIX';
        
        allTrades = data.trades;
        filteredTrades = [...allTrades];
        equityCurveData = data.equity_curve;
        lastBacktestMetrics = data.metrics;
        currentPage = 1;

        // Render Results
        renderKPIs(data.metrics);
        updateEquityChart();
        updateDistChart();
        applyFilters();
        
        resultsLayout.classList.remove('hidden');
    } catch (e) {
        alert('Backtest Error: ' + e.message);
        emptyState.classList.remove('hidden');
    } finally {
        loaderContainer.classList.add('hidden');
    }
}

// Render Key Metrics
function renderKPIs(metrics) {
    // Return
    kpiReturn.textContent = formatPercent(metrics.pct_return);
    kpiReturn.className = `kpi-value ${metrics.pct_return >= 0 ? 'positive' : 'negative'}`;
    kpiReturnDollar.textContent = `${metrics.total_pnl >= 0 ? '+' : ''}${formatCurrency(metrics.total_pnl)} Net PnL`;
    
    // Win Rate
    kpiWinRate.textContent = `${metrics.win_rate.toFixed(1)}%`;
    kpiWinLossRatio.textContent = `${metrics.wins} Wins / ${metrics.losses} Losses`;
    
    // PF
    kpiProfitFactor.textContent = metrics.profit_factor === 99.9 ? '99.9+' : metrics.profit_factor.toFixed(2);
    
    // Drawdown
    kpiDrawdown.textContent = `-${metrics.max_drawdown.toFixed(2)}%`;
    kpiDrawdown.className = `kpi-value ${metrics.max_drawdown === 0 ? 'positive' : 'negative'}`;
    
    // Sharpe
    kpiSharpe.textContent = metrics.sharpe_ratio.toFixed(2);
    
    // Avg Trade
    kpiAvgTrade.textContent = formatCurrency(metrics.avg_trade);
    kpiAvgTrade.className = `kpi-value ${metrics.avg_trade >= 0 ? 'positive' : 'negative'}`;
    kpiAvgWinLoss.textContent = `Win Avg: +$${Math.round(metrics.avg_win)} | Loss Avg: -$${Math.abs(Math.round(metrics.avg_loss))}`;

    // Stats Highlights
    statTotalDays.textContent = metrics.total_trades;
    statStartCap.textContent = formatCurrency(metrics.initial_capital);
    statEndCap.textContent = formatCurrency(metrics.final_capital);
    statBestTrade.textContent = formatCurrency(metrics.best_trade);
    statWorstTrade.textContent = formatCurrency(metrics.worst_trade);
    statFlatTrades.textContent = metrics.flat;

    // Streaks
    document.getElementById('kpiWinStreak').textContent = `${metrics.max_win_streak} day${metrics.max_win_streak !== 1 ? 's' : ''}`;
    document.getElementById('kpiLossStreak').textContent = `${metrics.max_loss_streak} day${metrics.max_loss_streak !== 1 ? 's' : ''}`;
    
    if (metrics.max_win_streak > 0 && metrics.win_streak_start && metrics.win_streak_end) {
        const start = formatDateString(metrics.win_streak_start);
        const end = formatDateString(metrics.win_streak_end);
        document.getElementById('kpiWinStreakDesc').textContent = `${start} - ${end}`;
        document.getElementById('statWinStreak').textContent = `${metrics.max_win_streak} days (${start} to ${end})`;
    } else {
        document.getElementById('kpiWinStreakDesc').textContent = 'Most consecutive profitable trading days.';
        document.getElementById('statWinStreak').textContent = '0 days';
    }

    if (metrics.max_loss_streak > 0 && metrics.loss_streak_start && metrics.loss_streak_end) {
        const start = formatDateString(metrics.loss_streak_start);
        const end = formatDateString(metrics.loss_streak_end);
        document.getElementById('kpiLossStreakDesc').textContent = `${start} - ${end}`;
        document.getElementById('statLossStreak').textContent = `${metrics.max_loss_streak} days (${start} to ${end})`;
    } else {
        document.getElementById('kpiLossStreakDesc').textContent = 'Most consecutive unprofitable trading days.';
        document.getElementById('statLossStreak').textContent = '0 days';
    }
}

// Draw Equity growth Curve
function updateEquityChart() {
    const ctx = document.getElementById('equityChart').getContext('2d');
    
    // Destroy previous instance
    if (equityChartInstance) {
        equityChartInstance.destroy();
    }

    const labels = equityCurveData.map(d => d.date);
    const dataPoints = currentChartMode === 'capital' 
        ? equityCurveData.map(d => d.capital)
        : equityCurveData.map(d => d.pct_return);

    // Glowing gradient
    const gradient = ctx.createLinearGradient(0, 0, 0, 350);
    gradient.addColorStop(0, 'rgba(6, 182, 212, 0.2)');
    gradient.addColorStop(1, 'rgba(6, 182, 212, 0.0)');

    equityChartInstance = new Chart(ctx, {
        type: 'line',
        data: {
            labels: labels,
            datasets: [{
                label: currentChartMode === 'capital' ? 'Portfolio Capital ($)' : 'Cumulative Return (%)',
                data: dataPoints,
                borderColor: '#06b6d4',
                borderWidth: 2,
                pointRadius: 0,
                pointHoverRadius: 5,
                fill: true,
                backgroundColor: gradient,
                tension: 0.1
            }]
        },
        options: {
            responsive: true,
            maintainAspectRatio: false,
            plugins: {
                legend: { display: false },
                tooltip: {
                    mode: 'index',
                    intersect: false,
                    backgroundColor: '#1f2937',
                    titleColor: '#9ca3af',
                    bodyColor: '#f3f4f6',
                    borderColor: 'rgba(255,255,255,0.08)',
                    borderWidth: 1,
                    callbacks: {
                        label: function(context) {
                            let label = context.dataset.label || '';
                            if (label) label += ': ';
                            if (currentChartMode === 'capital') {
                                label += formatCurrency(context.raw);
                            } else {
                                label += context.raw.toFixed(2) + '%';
                            }
                            return label;
                        },
                        afterBody: function(contexts) {
                            const context = contexts[0];
                            const dataIdx = context.dataIndex;
                            const dataPoint = equityCurveData[dataIdx];
                            if (dataPoint && dataPoint.exit_reason) {
                                return `Exit: ${dataPoint.exit_reason}`;
                            }
                            return '';
                        }
                    }
                }
            },
            scales: {
                x: {
                    grid: { color: 'rgba(255, 255, 255, 0.03)' },
                    ticks: { color: '#9ca3af', font: { size: 10 } }
                },
                y: {
                    grid: { color: 'rgba(255, 255, 255, 0.03)' },
                    ticks: { 
                        color: '#9ca3af',
                        font: { size: 10 },
                        callback: function(value) {
                            if (currentChartMode === 'capital') {
                                return '$' + value.toLocaleString();
                            }
                            return value + '%';
                        }
                    }
                }
            }
        }
    });
}

// Draw PnL Distribution Chart
function updateDistChart() {
    const ctx = document.getElementById('pnlDistChart').getContext('2d');

    if (distChartInstance) {
        distChartInstance.destroy();
    }

    // Bin the trades
    const bins = {
        '<-$5k': 0,
        '-$5k to -$1k': 0,
        '-$1k to -$100': 0,
        '-$100 to $0': 0,
        'Flat ($0)': 0,
        '$0 to $100': 0,
        '$100 to $1k': 0,
        '$1k to $5k': 0,
        '>$5k': 0
    };

    allTrades.forEach(t => {
        const pnl = t.pnl;
        if (pnl < -5000) bins['<-$5k']++;
        else if (pnl >= -5000 && pnl < -1000) bins['-$5k to -$1k']++;
        else if (pnl >= -1000 && pnl < -100) bins['-$1k to -$100']++;
        else if (pnl >= -100 && pnl < 0) bins['-$100 to $0']++;
        else if (pnl === 0) bins['Flat ($0)']++;
        else if (pnl > 0 && pnl <= 100) bins['$0 to $100']++;
        else if (pnl > 100 && pnl <= 1000) bins['$100 to $1k']++;
        else if (pnl > 1000 && pnl <= 5000) bins['$1k to $5k']++;
        else if (pnl > 5000) bins['>$5k']++;
    });

    const labels = Object.keys(bins);
    const data = Object.values(bins);
    
    // Color mapping
    const backgroundColors = labels.map(label => {
        if (label.includes('Flat')) return 'rgba(107, 114, 128, 0.4)';
        if (label.includes('-') || label.includes('<')) return 'rgba(239, 68, 68, 0.4)'; // Red
        return 'rgba(16, 185, 129, 0.4)'; // Green
    });

    const borderColors = labels.map(label => {
        if (label.includes('Flat')) return 'rgba(107, 114, 128, 0.8)';
        if (label.includes('-') || label.includes('<')) return '#ef4444'; // Red
        return '#10b981'; // Green
    });

    distChartInstance = new Chart(ctx, {
        type: 'bar',
        data: {
            labels: labels,
            datasets: [{
                data: data,
                backgroundColor: backgroundColors,
                borderColor: borderColors,
                borderWidth: 1,
                borderRadius: 4
            }]
        },
        options: {
            responsive: true,
            maintainAspectRatio: false,
            plugins: {
                legend: { display: false },
                tooltip: {
                    backgroundColor: '#1f2937',
                    titleColor: '#9ca3af',
                    bodyColor: '#f3f4f6',
                    borderColor: 'rgba(255,255,255,0.08)',
                    borderWidth: 1
                }
            },
            scales: {
                x: {
                    grid: { display: false },
                    ticks: { color: '#9ca3af', font: { size: 9 }, maxRotation: 45, minRotation: 45 }
                },
                y: {
                    grid: { color: 'rgba(255, 255, 255, 0.03)' },
                    ticks: { color: '#9ca3af', font: { size: 10 } }
                }
            }
        }
    });
}

// Filters & Search logic
function applyFilters() {
    const activeFilterBtn = document.querySelector('.filter-btn.btn-active');
    const filterType = activeFilterBtn ? activeFilterBtn.dataset.filter : 'all';
    const searchQuery = logSearch.value.toLowerCase().trim();

    filteredTrades = allTrades.filter(t => {
        // Search filter
        const matchSearch = t.date.includes(searchQuery) ||
                            t.short_put.toString().includes(searchQuery) ||
                            t.short_call.toString().includes(searchQuery);
        
        if (!matchSearch) return false;

        // Button status filter
        if (filterType === 'wins') return t.pnl > 0;
        if (filterType === 'losses') return t.pnl < 0;
        return true;
    });

    renderTable();
}

// Populate table rows dynamically based on page
function renderTable() {
    logTableBody.innerHTML = '';
    
    const startIndex = (currentPage - 1) * rowsPerPage;
    const endIndex = Math.min(startIndex + rowsPerPage, filteredTrades.length);
    const paginatedTrades = filteredTrades.slice(startIndex, endIndex);

    if (paginatedTrades.length === 0) {
        logTableBody.innerHTML = `<tr><td colspan="12" style="text-align: center; color: var(--color-text-muted); padding: 30px;">No matching trading records found.</td></tr>`;
        paginationInfo.textContent = 'Showing 0-0 of 0 trades';
        btnPrevPage.disabled = true;
        btnNextPage.disabled = true;
        pageNumbers.innerHTML = '';
        return;
    }

    paginatedTrades.forEach(t => {
        const tr = document.createElement('tr');
        
        let pnlBadge = `<span class="badge badge-flat">Flat</span>`;
        if (t.pnl > 0) pnlBadge = `<span class="badge badge-win">+$${t.pnl.toLocaleString()}</span>`;
        else if (t.pnl < 0) pnlBadge = `<span class="badge badge-loss">-$${Math.abs(t.pnl).toLocaleString()}</span>`;

        const sourceClass = t.source.includes('Hourly') ? '' : 'interpolated';

        const dateObj = new Date(t.date + 'T00:00:00');
        const weekday = dateObj.toLocaleDateString('en-US', { weekday: 'short' });

        let exitBadge = '';
        if (t.exit_reason.includes('Take Profit')) {
            exitBadge = `<span class="badge badge-win"><i class="fa-solid fa-circle-check"></i> ${t.exit_reason}</span>`;
        } else if (t.exit_reason.includes('Stop Loss')) {
            exitBadge = `<span class="badge badge-loss"><i class="fa-solid fa-triangle-exclamation"></i> ${t.exit_reason}</span>`;
        } else if (t.exit_reason === 'Expiration') {
            exitBadge = `<span class="badge badge-flat"><i class="fa-solid fa-hourglass-end"></i> Expired</span>`;
        } else {
            exitBadge = `<span class="badge badge-flat"><i class="fa-solid fa-clock"></i> ${t.exit_reason}</span>`;
        }
        
        const sourceBadge = `<span class="badge-source ${sourceClass}" style="margin-top: 4px; display: inline-block;">${t.source}</span>`;

        tr.innerHTML = `
            <td><strong>${weekday}, ${t.date}</strong></td>
            <td>$${t.entry_price.toFixed(2)}</td>
            <td>$${t.exit_price.toFixed(2)}</td>
            <td>${t.vix.toFixed(2)}%</td>
            <td>
                <span style="color: var(--color-text-secondary); font-size:11px;">S: ${t.short_put}</span><br>
                <span style="color: var(--color-text-muted); font-size:11px;">L: ${t.long_put}</span>
            </td>
            <td>
                <span style="color: var(--color-text-secondary); font-size:11px;">S: ${t.short_call}</span><br>
                <span style="color: var(--color-text-muted); font-size:11px;">L: ${t.long_call}</span>
            </td>
            <td>$${t.net_credit.toFixed(2)}</td>
            <td>$${t.debit_exit.toFixed(2)}</td>
            <td>${t.contracts}</td>
            <td>${pnlBadge}</td>
            <td><strong>$${t.capital.toLocaleString()}</strong></td>
            <td>
                ${exitBadge}<br>
                ${sourceBadge}
            </td>
        `;
        logTableBody.appendChild(tr);
    });

    // Update pagination controls
    paginationInfo.textContent = `Showing ${startIndex + 1}-${endIndex} of ${filteredTrades.length} days`;
    btnPrevPage.disabled = currentPage === 1;
    
    const totalPages = Math.ceil(filteredTrades.length / rowsPerPage);
    btnNextPage.disabled = currentPage === totalPages;

    renderPaginationLinks(totalPages);
}

// Draw pagination links
function renderPaginationLinks(totalPages) {
    pageNumbers.innerHTML = '';
    
    const maxVisiblePages = 5;
    let startPage = Math.max(1, currentPage - 2);
    let endPage = Math.min(totalPages, startPage + maxVisiblePages - 1);
    
    if (endPage - startPage < maxVisiblePages - 1) {
        startPage = Math.max(1, endPage - maxVisiblePages + 1);
    }

    if (startPage > 1) {
        const link = document.createElement('button');
        link.className = 'page-link';
        link.textContent = '1';
        link.onclick = () => { currentPage = 1; renderTable(); };
        pageNumbers.appendChild(link);
        
        if (startPage > 2) {
            const ellipsis = document.createElement('span');
            ellipsis.className = 'page-ellipsis';
            ellipsis.textContent = '...';
            pageNumbers.appendChild(ellipsis);
        }
    }

    for (let i = startPage; i <= endPage; i++) {
        const link = document.createElement('button');
        link.className = `page-link ${i === currentPage ? 'active' : ''}`;
        link.textContent = i;
        link.onclick = () => { currentPage = i; renderTable(); };
        pageNumbers.appendChild(link);
    }

    if (endPage < totalPages) {
        if (endPage < totalPages - 1) {
            const ellipsis = document.createElement('span');
            ellipsis.className = 'page-ellipsis';
            ellipsis.textContent = '...';
            pageNumbers.appendChild(ellipsis);
        }
        
        const link = document.createElement('button');
        link.className = 'page-link';
        link.textContent = totalPages;
        link.onclick = () => { currentPage = totalPages; renderTable(); };
        pageNumbers.appendChild(link);
    }
}

// Export Trades Log to CSV
function exportToCSV() {
    if (filteredTrades.length === 0) return;

    let csvContent = "";
    
    // Add summary metadata if available
    if (lastBacktestMetrics) {
        const symClean = document.getElementById('underlyingSymbol').value.replace('^', '');
        const entryT = document.getElementById('entryTime').value;
        const exitT = document.getElementById('exitTime').value;
        const tpVal = document.getElementById('takeProfit').value;
        const slVal = document.getElementById('stopLoss').value;
        
        csvContent += `# === Iron Condor Backtest Summary ===\n`;
        csvContent += `# Symbol: ${symClean}\n`;
        csvContent += `# Entry Time: ${entryT}\n`;
        csvContent += `# Exit Time: ${exitT}\n`;
        csvContent += `# Take Profit Target: ${tpVal > 0 && tpVal < 100 ? tpVal + '%' : 'Disabled'}\n`;
        csvContent += `# Stop Loss Limit: ${slVal > 0 ? slVal + 'x Credit' : 'Disabled'}\n`;
        csvContent += `# Date Range: ${startDateInput.value} to ${endDateInput.value}\n`;
        csvContent += `# Initial Capital: $${lastBacktestMetrics.initial_capital.toLocaleString()}\n`;
        csvContent += `# Final Capital: $${lastBacktestMetrics.final_capital.toLocaleString()}\n`;
        csvContent += `# Total PnL: $${lastBacktestMetrics.total_pnl.toLocaleString()}\n`;
        csvContent += `# Net Return: ${lastBacktestMetrics.pct_return.toFixed(2)}%\n`;
        csvContent += `# Win Rate: ${lastBacktestMetrics.win_rate.toFixed(1)}%\n`;
        csvContent += `# Sharpe Ratio: ${lastBacktestMetrics.sharpe_ratio.toFixed(2)}\n`;
        csvContent += `# Max Drawdown: ${lastBacktestMetrics.max_drawdown.toFixed(2)}%\n`;
        csvContent += `# Profit Factor: ${lastBacktestMetrics.profit_factor.toFixed(2)}\n`;
        csvContent += `# Max Win Streak: ${lastBacktestMetrics.max_win_streak} days\n`;
        csvContent += `# Max Loss Streak: ${lastBacktestMetrics.max_loss_streak} days\n`;
        csvContent += `# Total Trade Days: ${lastBacktestMetrics.total_trades}\n`;
        csvContent += `# ====================================\n\n`;
    }

    // Header
    const symClean = document.getElementById('underlyingSymbol').value.replace('^', '');
    const entryT = document.getElementById('entryTime').value;
    const exitT = document.getElementById('exitTime').value;
    const volIdx = document.getElementById('underlyingSymbol').value === '^NDX' ? 'VXN' : 'VIX';
    csvContent += `Date,${symClean} Price (${entryT}),${symClean} Price (${exitT}),${volIdx},Short Put Strike,Long Put Strike,Short Call Strike,Long Call Strike,Put Delta,Call Delta,Gross Credit,Net Credit,Debit Exit,Contracts,Trade PnL,Portfolio Capital,Exit Status,Source\n`;

    filteredTrades.forEach(t => {
        const row = [
            t.date,
            t.entry_price,
            t.exit_price,
            t.vix,
            t.short_put,
            t.long_put,
            t.short_call,
            t.long_call,
            t.put_delta,
            t.call_delta,
            t.gross_credit,
            t.net_credit,
            t.debit_exit,
            t.contracts,
            t.pnl,
            t.capital,
            t.exit_reason,
            t.source
        ].join(",");
        csvContent += row + "\n";
    });

    const blob = new Blob([csvContent], { type: 'text/csv;charset=utf-8;' });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.setAttribute("href", url);
    link.setAttribute("download", `${symClean.toLowerCase()}_iron_condor_backtest_${startDateInput.value}_to_${endDateInput.value}.csv`);
    document.body.appendChild(link);
    link.click();
    document.body.removeChild(link);
    URL.revokeObjectURL(url);
}
