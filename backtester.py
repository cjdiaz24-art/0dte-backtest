import math
import numpy as np
import pandas as pd
from datetime import datetime

def standard_normal_cdf(x):
    """
    Cumulative distribution function of the standard normal distribution.
    Uses math.erf for high accuracy and no scipy dependency.
    """
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))

def black_scholes_option(S, K, t, r, sigma, option_type="call"):
    """
    Calculates the Black-Scholes price and delta of an option.
    S: Underlying price
    K: Strike price
    t: Time to expiration in years
    r: Risk-free interest rate (e.g. 0.05 for 5%)
    sigma: Volatility (e.g. 0.20 for 20%)
    """
    # Guard against invalid values
    if t <= 0:
        # At expiration
        if option_type == "call":
            price = max(0.0, S - K)
            delta = 1.0 if S > K else 0.0
        else:
            price = max(0.0, K - S)
            delta = -1.0 if S < K else 0.0
        return price, delta

    # Guard against zero volatility
    sigma = max(0.0001, sigma)

    d1 = (math.log(S / K) + (r + 0.5 * sigma ** 2) * t) / (sigma * math.sqrt(t))
    d2 = d1 - sigma * math.sqrt(t)

    if option_type == "call":
        price = S * standard_normal_cdf(d1) - K * math.exp(-r * t) * standard_normal_cdf(d2)
        delta = standard_normal_cdf(d1)
    else:
        price = K * math.exp(-r * t) * standard_normal_cdf(-d2) - S * standard_normal_cdf(-d1)
        delta = standard_normal_cdf(d1) - 1.0

    return price, delta

def find_strike_for_delta(S, t, r, sigma, target_delta, option_type="call"):
    """
    Scans option strikes to find the one closest to target_delta.
    Strikes are scanned in 5-point increments (standard SPX options).
    target_delta: Positive value (e.g. 0.10) for both call and put (we handle signs internally).
    """
    best_strike = None
    best_diff = float("inf")
    best_price = 0.0
    best_delta = 0.0

    if option_type == "call":
        # Scan upwards starting from S
        start_strike = int(S // 5) * 5
        # Scan up to +30% OOTM
        for i in range(150):
            strike = start_strike + (i * 5)
            price, delta = black_scholes_option(S, strike, t, r, sigma, "call")
            diff = abs(delta - target_delta)
            if diff < best_diff:
                best_diff = diff
                best_strike = strike
                best_price = price
                best_delta = delta
            # If delta drops way below target, we can stop
            if delta < target_delta * 0.1:
                break
    else:
        # Scan downwards starting from S
        start_strike = int((S // 5) + 1) * 5
        # Scan down to -30% OOTM
        for i in range(150):
            strike = start_strike - (i * 5)
            if strike <= 0:
                break
            price, delta = black_scholes_option(S, strike, t, r, sigma, "put")
            diff = abs(abs(delta) - target_delta)
            if diff < best_diff:
                best_diff = diff
                best_strike = strike
                best_price = price
                best_delta = delta
            # If delta magnitude drops way below target, we can stop
            if abs(delta) < target_delta * 0.1:
                break

    return best_strike, best_price, best_delta

class SPXIronCondorBacktester:
    def __init__(self, data_df):
        self.data = data_df
    def run(self, 
            start_date_str, 
            end_date_str, 
            entry_time="12:00",
            exit_time="16:00",
            take_profit=50.0,
            stop_loss=3.0,
            short_delta=0.10, 
            wing_width=10.0, 
            slippage=0.10, 
            initial_capital=100000.0,
            position_sizing="capital_pct", # "capital_pct" or "fixed"
            sizing_val=10.0, # 10% of capital or 10 contracts
            volatility_multiplier=1.5, # 0DTE Volatility premium multiplier
            risk_free_rate=0.04):
        """
        Runs the backtest over the selected range and parameters.
        """
        # Filter dates
        df_filtered = self.data[
            (self.data["date_str"] >= start_date_str) & 
            (self.data["date_str"] <= end_date_str)
        ].copy()

        if df_filtered.empty:
            return {"error": "No trading days found in the selected date range."}

        # Parse entry and exit times to floats
        try:
            entry_h, entry_m = map(float, entry_time.split(":"))
            exit_h, exit_m = map(float, exit_time.split(":"))
            entry_hour = entry_h + entry_m / 60.0
            exit_hour = exit_h + exit_m / 60.0
        except Exception:
            return {"error": f"Invalid entry_time ({entry_time}) or exit_time ({exit_time}) format."}

        if entry_hour >= exit_hour:
            return {"error": "Exit time must be strictly after entry time."}

        # Determine candidate hour checkpoints for intraday SL/TP evaluation
        candidate_hours = ["10:00", "12:00", "14:00", "15:00", "15:30", "16:00"]
        
        def parse_time_to_float(t_str):
            h, m = map(float, t_str.split(":"))
            return h + m / 60.0

        entry_val = parse_time_to_float(entry_time)
        exit_val = parse_time_to_float(exit_time)
        
        checkpoints = []
        for h_str in candidate_hours:
            h_val = parse_time_to_float(h_str)
            if h_val > entry_val and h_val <= exit_val:
                checkpoints.append(h_str)

        # Calculate time to expiration at entry (hours to 4 PM expiration, scaled to years)
        t_entry = max(0.0, 16.0 - entry_hour) / (24.0 * 365.0)

        # Dynamic column keys in data
        entry_col = f"price_{entry_time.replace(':', '_')}"
        exit_col = f"price_{exit_time.replace(':', '_')}"

        # Double check that columns exist in dataframe
        if entry_col not in df_filtered.columns or exit_col not in df_filtered.columns:
            return {"error": f"Underlying prices for entry time {entry_time} or exit time {exit_time} not available."}

        capital = initial_capital
        peak_capital = initial_capital
        
        trades = []
        equity_curve = []
        
        # Add initial state
        equity_curve.append({
            "date": df_filtered.iloc[0]["date_str"],
            "capital": capital,
            "pnl": 0.0,
            "cum_pnl": 0.0,
            "pct_return": 0.0,
            "exit_reason": "Initial State"
        })

        for idx, row in df_filtered.iterrows():
            date_str = row["date_str"]
            S_entry = row[entry_col]
            vix = row["vix"]
            
            # Apply volatility multiplier for 0DTE implied volatility simulation
            sigma = (vix / 100.0) * volatility_multiplier

            # 1. Find short put strike (closest to -short_delta)
            short_put_strike, sp_price, sp_delta = find_strike_for_delta(
                S_entry, t_entry, risk_free_rate, sigma, short_delta, "put"
            )

            # 2. Find short call strike (closest to short_delta)
            short_call_strike, sc_price, sc_delta = find_strike_for_delta(
                S_entry, t_entry, risk_free_rate, sigma, short_delta, "call"
            )

            # 3. Long legs
            long_put_strike = short_put_strike - wing_width
            long_call_strike = short_call_strike + wing_width

            # 4. Calculate prices of long options
            lp_price, _ = black_scholes_option(S_entry, long_put_strike, t_entry, risk_free_rate, sigma, "put")
            lc_price, _ = black_scholes_option(S_entry, long_call_strike, t_entry, risk_free_rate, sigma, "call")

            # 5. Credits
            put_credit = sp_price - lp_price
            call_credit = sc_price - lc_price
            
            # Iron Condor gross credit
            gross_credit = put_credit + call_credit
            
            # Slippage per leg (4 legs total)
            total_slippage = 4.0 * slippage
            net_credit = max(0.0, gross_credit - total_slippage)

            # 6. Simulate Intraday Checkpoints for Stop Loss & Take Profit
            debit_exit = 0.0
            S_exit = row[exit_col]
            exit_reason = "Expiration" if exit_time == "16:00" else "Target Time"
            
            for cp_time in checkpoints:
                cp_hour = parse_time_to_float(cp_time)
                t_cp = max(0.0, 16.0 - cp_hour) / (24.0 * 365.0)
                
                # Get index price at this checkpoint
                cp_col = f"price_{cp_time.replace(':', '_')}"
                S_cp = row[cp_col]
                
                # Calculate debit to close at this checkpoint
                if t_cp <= 0:
                    # Expiration value
                    put_loss = min(wing_width, max(0.0, short_put_strike - S_cp))
                    call_loss = min(wing_width, max(0.0, S_cp - short_call_strike))
                    debit_cp = put_loss + call_loss
                else:
                    # BS early close value
                    sp_cp_price, _ = black_scholes_option(S_cp, short_put_strike, t_cp, risk_free_rate, sigma, "put")
                    lp_cp_price, _ = black_scholes_option(S_cp, long_put_strike, t_cp, risk_free_rate, sigma, "put")
                    sc_cp_price, _ = black_scholes_option(S_cp, short_call_strike, t_cp, risk_free_rate, sigma, "call")
                    lc_cp_price, _ = black_scholes_option(S_cp, long_call_strike, t_cp, risk_free_rate, sigma, "call")
                    
                    put_exit_val = min(wing_width, max(0.0, sp_cp_price - lp_cp_price))
                    call_exit_val = min(wing_width, max(0.0, sc_cp_price - lc_cp_price))
                    debit_cp = put_exit_val + call_exit_val
                
                # Check Take Profit
                if take_profit > 0.0 and take_profit < 100.0:
                    tp_threshold = net_credit * (1.0 - take_profit / 100.0)
                    if debit_cp <= tp_threshold:
                        debit_exit = debit_cp
                        S_exit = S_cp
                        exit_reason = f"Take Profit ({cp_time})"
                        break
                
                # Check Stop Loss
                if stop_loss > 0.0:
                    sl_threshold = net_credit * stop_loss
                    if debit_cp >= sl_threshold:
                        debit_exit = debit_cp
                        S_exit = S_cp
                        exit_reason = f"Stop Loss ({cp_time})"
                        break
                
                # If we completed without trigger, close at exit_time
                if cp_time == exit_time:
                    debit_exit = debit_cp
                    S_exit = S_cp

            # PnL per share
            pnl_per_share = net_credit - debit_exit
            
            # 7. Position Sizing
            margin_per_contract = wing_width * 100.0 # Width of the wing is the risk
            
            if position_sizing == "capital_pct":
                allocated_capital = capital * (sizing_val / 100.0)
                contracts = math.floor(allocated_capital / margin_per_contract)
            else:
                # Fixed contracts
                contracts = int(sizing_val)

            # If capital is too low to trade even 1 contract, skip or trade 0
            if contracts < 1:
                contracts = 0
                trade_pnl = 0.0
            else:
                trade_pnl = pnl_per_share * 100.0 * contracts

            # Update capital
            capital += trade_pnl
            peak_capital = max(peak_capital, capital)
            drawdown = (peak_capital - capital) / peak_capital

            trades.append({
                "date": date_str,
                "entry_price": round(S_entry, 2),
                "exit_price": round(S_exit, 2),
                "vix": round(vix, 2),
                "short_put": short_put_strike,
                "long_put": long_put_strike,
                "short_call": short_call_strike,
                "long_call": long_call_strike,
                "put_delta": round(sp_delta, 3),
                "call_delta": round(sc_delta, 3),
                "gross_credit": round(gross_credit, 2),
                "net_credit": round(net_credit, 2),
                "debit_exit": round(debit_exit, 2),
                "pnl_per_share": round(pnl_per_share, 2),
                "contracts": contracts,
                "pnl": round(trade_pnl, 2),
                "capital": round(capital, 2),
                "drawdown": round(drawdown * 100, 2),
                "source": row["source"],
                "exit_reason": exit_reason
            })

            equity_curve.append({
                "date": date_str,
                "capital": round(capital, 2),
                "pnl": round(trade_pnl, 2),
                "cum_pnl": round(capital - initial_capital, 2),
                "pct_return": round(((capital - initial_capital) / initial_capital) * 100, 2),
                "exit_reason": exit_reason
            })
        trades_df = pd.DataFrame(trades)
        
        total_trades = len(trades_df)
        winning_trades = trades_df[trades_df["pnl"] > 0]
        losing_trades = trades_df[trades_df["pnl"] < 0]
        flat_trades = trades_df[trades_df["pnl"] == 0]
        
        num_wins = len(winning_trades)
        num_losses = len(losing_trades)
        
        win_rate = (num_wins / total_trades * 100.0) if total_trades > 0 else 0.0
        
        total_pnl = capital - initial_capital
        pct_return = (total_pnl / initial_capital) * 100.0
        
        avg_win = winning_trades["pnl"].mean() if num_wins > 0 else 0.0
        avg_loss = losing_trades["pnl"].mean() if num_losses > 0 else 0.0
        avg_trade = trades_df["pnl"].mean() if total_trades > 0 else 0.0
        
        gross_profit = winning_trades["pnl"].sum()
        gross_loss = abs(losing_trades["pnl"].sum())
        profit_factor = float(gross_profit / gross_loss) if gross_loss > 0 else float("inf")
        if profit_factor == float("inf") and gross_profit > 0:
            profit_factor = 99.9
        elif profit_factor == float("inf"):
            profit_factor = 0.0

        # Calculate max drawdown
        max_dd = float(trades_df["drawdown"].max()) if total_trades > 0 else 0.0
        
        # Calculate Sharpe Ratio (using daily capital returns)
        eq_df = pd.DataFrame(equity_curve)
        eq_df["daily_return"] = eq_df["capital"].pct_change().fillna(0.0)
        daily_std = eq_df["daily_return"].std()
        daily_mean = eq_df["daily_return"].mean()
        
        sharpe_ratio = 0.0
        if daily_std > 0:
            sharpe_ratio = float((daily_mean / daily_std) * math.sqrt(252.0))

        best_trade = float(trades_df["pnl"].max()) if total_trades > 0 else 0.0
        worst_trade = float(trades_df["pnl"].min()) if total_trades > 0 else 0.0

        # Calculate streaks (consecutive days of winning or losing)
        max_win_streak = 0
        max_loss_streak = 0
        current_win_streak = 0
        current_loss_streak = 0
        
        win_streak_start = None
        win_streak_end = None
        loss_streak_start = None
        loss_streak_end = None
        
        current_win_start = None
        current_loss_start = None
        
        if total_trades > 0:
            for idx, row in trades_df.iterrows():
                pnl = row["pnl"]
                date = row["date"]
                if pnl > 0:
                    if current_win_streak == 0:
                        current_win_start = date
                    current_win_streak += 1
                    current_loss_streak = 0
                    current_loss_start = None
                    if current_win_streak > max_win_streak:
                        max_win_streak = current_win_streak
                        win_streak_start = current_win_start
                        win_streak_end = date
                elif pnl < 0:
                    if current_loss_streak == 0:
                        current_loss_start = date
                    current_loss_streak += 1
                    current_win_streak = 0
                    current_win_start = None
                    if current_loss_streak > max_loss_streak:
                        max_loss_streak = current_loss_streak
                        loss_streak_start = current_loss_start
                        loss_streak_end = date
                else:
                    current_win_streak = 0
                    current_loss_streak = 0
                    current_win_start = None
                    current_loss_start = None

        metrics = {
            "initial_capital": round(float(initial_capital), 2),
            "final_capital": round(float(capital), 2),
            "total_pnl": round(float(total_pnl), 2),
            "pct_return": round(float(pct_return), 2),
            "total_trades": int(total_trades),
            "wins": int(num_wins),
            "losses": int(num_losses),
            "flat": int(len(flat_trades)),
            "win_rate": round(float(win_rate), 2),
            "profit_factor": round(float(profit_factor), 2),
            "sharpe_ratio": round(float(sharpe_ratio), 2),
            "max_drawdown": round(float(max_dd), 2),
            "avg_win": round(float(avg_win), 2),
            "avg_loss": round(float(avg_loss), 2),
            "avg_trade": round(float(avg_trade), 2),
            "best_trade": round(best_trade, 2),
            "worst_trade": round(worst_trade, 2),
            "max_win_streak": int(max_win_streak),
            "max_loss_streak": int(max_loss_streak),
            "win_streak_start": win_streak_start or "",
            "win_streak_end": win_streak_end or "",
            "loss_streak_start": loss_streak_start or "",
            "loss_streak_end": loss_streak_end or ""
        }

        # Clean JSON types (convert numpy floats/ints to native python)
        clean_trades = []
        for t in trades:
            clean_trade = {}
            for k, v in t.items():
                if isinstance(v, (np.integer, int)):
                    clean_trade[k] = int(v)
                elif isinstance(v, (np.floating, float)):
                    clean_trade[k] = float(v)
                else:
                    clean_trade[k] = v
            clean_trades.append(clean_trade)

        clean_equity = []
        for eq in equity_curve:
            clean_eq = {}
            for k, v in eq.items():
                if isinstance(v, (np.integer, int)):
                    clean_eq[k] = int(v)
                elif isinstance(v, (np.floating, float)):
                    clean_eq[k] = float(v)
                else:
                    clean_eq[k] = v
            clean_equity.append(clean_eq)

        return {
            "metrics": metrics,
            "trades": clean_trades,
            "equity_curve": clean_equity
        }
