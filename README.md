# 0DTE Options Iron Condor Backtester
### *A Quantitative Black-Scholes Options Backtesting Terminal & Institutional Dashboard*

This application is a quantitative backtesting engine and web interface designed to simulate, analyze, and optimize **0DTE (Zero Days to Expiration) Iron Condor** options trading strategies. It evaluates performance over a 3-year historical period using real index price action and volatility benchmarks.

---

## 1. Information Being Analyzed

The system processes and aligns two primary streams of historical market data:
1. **Underlying Index Prices**: Daily and hourly historical data for:
   - **SPX** (S&P 500 Index - `^GSPC`)
   - **NDX** (Nasdaq 100 Index - `^NDX`)
   - **RUT** (Russell 2000 Index - `^RUT`)
2. **Volatility Benchmarks**: Daily implied volatility index levels:
   - **VIX** (CBOE Volatility Index - `^VIX`) for SPX and RUT
   - **VXN** (CBOE Nasdaq 100 Volatility Index - `^VXN`) for NDX

### Intraday Time Horizon
The backtester isolates intraday price configurations by extracting index prices at key times:
*   **10:00 AM** (Delayed Open / Morning Session)
*   **12:00 PM** (Noon / Lunch Session)
*   **02:00 PM** (Late Afternoon Session)
*   **03:00 PM** (Late Session Closeout)
*   **03:30 PM** (Pre-Close Closeout)
*   **04:00 PM** (Daily Close / Expiration)

Hourly data is retrieved for the last 730 days (Yahoo Finance limit). For historical data older than 730 days, the engine falls back to a linear intraday interpolation based on the daily Open and Close.

---

## 2. Methodology & Option Simulation

Because retail brokers do not provide affordable historical 0DTE options tick databases, this system uses an **industry-standard Black-Scholes simulator** to model option chains on the fly:

### 1. Implied Volatility (IV) Simulation
0DTE options carry an intraday volatility premium. The system estimates the option chain's IV ($\sigma$) using the index's corresponding daily volatility benchmark, modified by a user-defined **0DTE Vol Multiplier**:
$$\sigma_{0DTE} = \left(\frac{\text{VIX}}{100}\right) \times \text{Multiplier}$$

### 2. Strike Selection
At the user's selected **Entry Time**, the system scans strikes in standard index increments (e.g., 5-point steps) to locate strikes closest to the user's target **Short Delta** ($\delta$):
*   **Short Put Strike**: Strike closest to $-\text{Short Delta}$
*   **Short Call Strike**: Strike closest to $+\text{Short Delta}$

**Long Put** and **Long Call** protection strikes are established based on the selected **Wing Width** (e.g. 10 points):
$$\text{Long Put} = \text{Short Put} - \text{Wing Width}$$
$$\text{Long Call} = \text{Short Call} + \text{Wing Width}$$

### 3. Credit Pricing (Entry)
Option premiums are calculated using the Black-Scholes pricing formula for European-style options:
$$\text{Net Credit} = \text{Premium}(\text{Short Put}) + \text{Premium}(\text{Short Call}) - \text{Premium}(\text{Long Put}) - \text{Premium}(\text{Long Call})$$
Slippage cost is subtracted per contract leg (4 legs total) to reflect realistic execution friction.

### 4. Position Sizing & Margin
Each Iron Condor contract requires a margin collateral equal to the wing width times the option multiplier ($100):
$$\text{Margin Per Contract} = \text{Wing Width} \times \$100$$
Position sizes are calculated using either:
*   **Percent of Capital Mode**: Contracts traded = $\lfloor (\text{Current Capital} \times \text{Allocation } \%) / \text{Margin Per Contract} \rfloor$
*   **Fixed Contract Count Mode**: Traded size is constant.

### 5. Intraday Stop Loss & Take Profit Risk Management
To manage risk intraday, the engine simulates path-dependent trade execution by evaluating the position at hourly checkpoints between the **Entry Time** and **Exit Time** (supported checkpoint times: `10:00 AM`, `12:00 PM`, `2:00 PM`, `3:00 PM`, `3:30 PM`, `4:00 PM`).

At each checkpoint $cp$, the system retrieves the index price $S_{cp}$ and calculates the time to expiration $t_{cp}$ (hours to 4:00 PM settlement, scaled to years). The four option legs are priced using the Black-Scholes model at these parameters, yielding the buy-back debit cost to close the condor:
$$\text{Debit}_{cp} = \text{Premium}(\text{Short Put}) - \text{Premium}(\text{Long Put}) + \text{Premium}(\text{Short Call}) - \text{Premium}(\text{Long Call})$$

The engine checks this debit value against the user-defined thresholds:
1. **Take Profit (TP)**: If $\text{Debit}_{cp} \le \text{TP Threshold}$, where:
   $$\text{TP Threshold} = \text{Net Credit} \times \left(1.0 - \frac{\text{Take Profit } \%}{100.0}\right)$$
   The trade is closed immediately at $S_{cp}$, and the exit reason is logged as `Take Profit (Hour)`.
2. **Stop Loss (SL)**: If $\text{Debit}_{cp} \ge \text{SL Threshold}$, where:
   $$\text{SL Threshold} = \text{Net Credit} \times \text{Stop Loss Multiplier}$$
   The trade is stopped out immediately at $S_{cp}$, and the exit reason is logged as `Stop Loss (Hour)`.

If either threshold is breached, the loop terminates for the day, and subsequent checkpoints are skipped.

### 6. Settlement & Final Closing (Exit)
If neither stop loss nor take profit is triggered, the trade is held until the user's selected **Exit Time**:
*   **Held to Expiration (4:00 PM)**: Options are cash-settled based on their intrinsic values. Loss is calculated as:
    $$\text{Debit Exit} = \min(\text{Wing Width}, \max(0, \text{Short Put} - S_{exit})) + \min(\text{Wing Width}, \max(0, S_{exit} - \text{Short Call}))$$
*   **Early Exit (< 4:00 PM)**: The options are closed out early by buying back the short legs and selling the long legs. The system evaluates the remaining time to maturity ($t_{exit} > 0$) and prices all four legs using the Black-Scholes formula at the exit index price $S_{exit}$ to determine the debit cost to close.

---

## 3. Data Integration & APIs

*   **API Providers**:
    *   **Yahoo Finance API**: Used for broad historical charts (via standard query2 chart endpoints). This is the default provider and does not require credentials.
    *   **Finnhub API**: Integrate your API key from the [Finnhub Dashboard](https://finnhub.io/dashboard) to fetch stock and index candle data.
*   **API Key Configuration**: To use Finnhub, create a `.env` file in the root directory:
    ```env
    FINNHUB_API_KEY=your_actual_api_key_here
    ```
*   **Symbology & Graceful Fallback**:
    *   Finnhub's free tier has limitations fetching direct index quotes (like `^GSPC` or `^VIX`). The data manager automatically handles this by attempting the index directly, falling back to liquid ETF proxies (e.g. `SPY`, `QQQ`, `IWM`, `VIXY`, `VXX`), scaling them appropriately (e.g. 10x for SPY to approximate SPX), and finally falling back to Yahoo Finance if no data is found or the key is not set.
*   **Data Flow**:
    *   **Underlying Indexes & Volatility Index daily tables**: Synchronized to get historical dates.
    *   **Underlying index hourly tables**: Synchronized to get hourly index bars.
    *   **Caching**: Synced data is cached locally in a SQLite database (`data.db`) along with provider metadata, and pre-warmed in-memory upon FastAPI application startup.

---

## 4. Technology Stack

*   **Backend Server**:
    *   **FastAPI**: High-performance Python web framework for API routing.
    *   **SQLite3 / SQLAlchemy (via Pandas)**: Database storage and query cache.
    *   **Pandas / NumPy**: High-speed chronological alignment, processing, and statistical computing.
    *   **Pydantic**: JSON request schema validation.
    *   **Uvicorn**: ASGI web server implementation.
*   **Frontend Dashboard**:
    *   **Vanilla HTML5 & CSS3**: Custom design utilizing glassmorphism, responsive grid layouts, and visual dark themes.
    *   **Vanilla JavaScript (ES6+)**: Event handling, state management, asynchronous API calls, pagination, and CSV generation.
    *   **Chart.js**: Render portfolios' equity curves and P&L distribution frequency bar charts.
    *   **Font Awesome**: Premium iconography library.

---

## 5. Deployment and How to Use

### Prerequisites
*   Python 3.8 or higher.
*   Pip package manager.

### Quick Start Setup
The application includes a setup and launch script (`run.sh`).

1.  **Configure API Credentials (Optional)**:
    Create a `.env` file in the root of the project:
    ```env
    FINNHUB_API_KEY=your_api_key_here
    ```
    If this key is not configured or fails to retrieve data, the application will automatically fall back to Yahoo Finance.

2.  **Run the application wrapper**:
    ```bash
    chmod +x run.sh
    ./run.sh
    ```
    This script will:
    *   Create a virtual environment (`venv/`) if it does not exist.
    *   Upgrade `pip` and install dependencies listed in `requirements.txt`.
    *   Start the FastAPI development server using Uvicorn.

2.  **Open the dashboard**:
    Navigate your browser to: **`http://localhost:8000`**

### Usage Guide
1.  **Choose Strategy Parameters**:
    *   Select the **Underlying Symbol** (SPX, NDX, or RUT).
    *   Pick your **Start Date** and **End Date** (the calendar input constraints adjust dynamically based on your chosen index's database scope).
    *   Set **Entry Time** (e.g. 12:00 PM) and **Exit Time** (e.g. 04:00 PM Expiration).
    *   Adjust short options **Delta**, protection **Wing Width**, **Volatility Multiplier**, and **Slippage**.
    *   Configure **Position Sizing Mode** (Capital % or Fixed Contracts).
2.  **Run Simulation**:
    *   Click **Run Backtest**.
    *   The results will populate instantly, showing cumulative performance curves, profit factors, drawdowns, and Sharpe ratios.
3.  **Analyze & Export**:
    *   Use the **Transaction & Trade Log** search box and filter buttons (All, Wins, Losses) to inspect specific trades.
    *   Click **Export CSV** to download a spreadsheet complete with summary performance metadata headers to analyze in detail using Excel, python scripts, or AI assistants.
