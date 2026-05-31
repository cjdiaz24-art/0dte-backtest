import os
import time
import sqlite3
import requests
import pandas as pd
from datetime import datetime, timezone, timedelta

# Standard headers for Yahoo Finance
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
}

DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data.db")

def fetch_yahoo_chart(ticker, period1, period2, interval="1d"):
    """
    Directly queries Yahoo Finance query2 v8 chart API.
    """
    url = f"https://query2.finance.yahoo.com/v8/finance/chart/{ticker}"
    params = {
        "period1": int(period1),
        "period2": int(period2),
        "interval": interval
    }
    try:
        response = requests.get(url, params=params, headers=HEADERS, timeout=15)
        if response.status_code != 200:
            print(f"Error fetching {ticker} ({interval}): Status {response.status_code}")
            return None
        
        data = response.json()
        if not data.get("chart", {}).get("result"):
            print(f"No result found for {ticker} ({interval})")
            return None
            
        result = data["chart"]["result"][0]
        timestamps = result.get("timestamp", [])
        if not timestamps:
            return None
            
        indicators = result.get("indicators", {}).get("quote", [{}])[0]
        
        df = pd.DataFrame({
            "timestamp": timestamps,
            "open": indicators.get("open", []),
            "high": indicators.get("high", []),
            "low": indicators.get("low", []),
            "close": indicators.get("close", []),
            "volume": indicators.get("volume", [])
        })
        
        # Drop rows where close is null
        df = df.dropna(subset=["close"])
        return df
    except Exception as e:
        print(f"Exception fetching {ticker} ({interval}): {e}")
        return None

SYMBOL_MAP = {
    "^GSPC": {"name": "spx", "vol": "^VIX"},
    "^NDX": {"name": "ndx", "vol": "^VXN"},
    "^RUT": {"name": "rut", "vol": "^VIX"}
}

def process_and_align_data(force_refresh=False):
    """
    Downloads historical data for ^GSPC, ^NDX, ^RUT and volatility indexes ^VIX, ^VXN.
    Caches them to SQLite database.
    """
    if not force_refresh and os.path.exists(DB_PATH):
        # Check if database has all necessary tables and they are not empty
        conn = sqlite3.connect(DB_PATH)
        try:
            cursor = conn.cursor()
            all_exist = True
            for sym, info in SYMBOL_MAP.items():
                name = info["name"]
                cursor.execute(f"SELECT COUNT(*) FROM {name}_daily")
                count = cursor.fetchone()[0]
                if count == 0:
                    all_exist = False
                    break
            if all_exist:
                conn.close()
                print("Data loaded from cache for all symbols.")
                return True
        except Exception:
            pass
        finally:
            conn.close()

    print("Fetching data from Yahoo Finance...")
    end_time = int(time.time())
    # 3.2 years ago + some buffer
    start_time_daily = end_time - int(3.2 * 365 * 24 * 3600) 
    # 730 days limit for hourly
    start_time_hourly = end_time - int(720 * 24 * 3600) 

    conn = sqlite3.connect(DB_PATH)
    fetched_vols = {}

    for sym, info in SYMBOL_MAP.items():
        name = info["name"]
        vol_ticker = info["vol"]
        
        print(f"Fetching underlying data for {sym}...")
        df_daily = fetch_yahoo_chart(sym, start_time_daily, end_time, "1d")
        df_hourly = fetch_yahoo_chart(sym, start_time_hourly, end_time, "1h")
        
        if df_daily is None or df_daily.empty:
            print(f"Failed to fetch daily data for {sym}.")
            conn.close()
            return False
            
        # Store underlying
        df_daily.to_sql(f"{name}_daily", conn, if_exists="replace", index=False)
        if df_hourly is not None and not df_hourly.empty:
            df_hourly.to_sql(f"{name}_hourly", conn, if_exists="replace", index=False)
        else:
            # Create empty table with proper schema to avoid sqlite query crashes
            empty_df = pd.DataFrame(columns=["timestamp", "open", "high", "low", "close"])
            empty_df.to_sql(f"{name}_hourly", conn, if_exists="replace", index=False)

        # Fetch volatility index if not already fetched in this run
        if vol_ticker not in fetched_vols:
            print(f"Fetching volatility index {vol_ticker}...")
            df_vol = fetch_yahoo_chart(vol_ticker, start_time_daily, end_time, "1d")
            if df_vol is not None and not df_vol.empty:
                vol_name = vol_ticker.replace("^", "").lower()
                df_vol.to_sql(f"{vol_name}_daily", conn, if_exists="replace", index=False)
                fetched_vols[vol_ticker] = vol_name
            else:
                print(f"Failed to fetch volatility index {vol_ticker}.")
                conn.close()
                return False
                
    conn.commit()
    conn.close()
    print("All symbols data processed and saved to database.")
    return True

def estimate_price_at_hour(daily_open, daily_close, hour_float):
    """
    Linearly estimates the asset price at a specific hour of the trading day.
    Market hours: 9:30 AM (9.5) to 4:00 PM (16.0).
    """
    if hour_float <= 9.5:
        return daily_open
    if hour_float >= 16.0:
        return daily_close
    fraction = (hour_float - 9.5) / 6.5
    return daily_open + fraction * (daily_close - daily_open)

def get_backtest_data(symbol="^GSPC"):
    """
    Loads daily and hourly data for the selected symbol and aligns them.
    Extracts hourly prices for multiple time steps (10:00 AM, 12:00 PM, 2:00 PM, 3:00 PM, 3:30 PM, 4:00 PM) if available.
    """
    if symbol not in SYMBOL_MAP:
        raise ValueError(f"Unsupported symbol: {symbol}")
        
    info = SYMBOL_MAP[symbol]
    name = info["name"]
    vol_name = info["vol"].replace("^", "").lower()
    
    if not os.path.exists(DB_PATH):
        success = process_and_align_data()
        if not success:
            raise Exception("Failed to retrieve market data.")

    conn = sqlite3.connect(DB_PATH)
    
    # Load daily underlying
    df_underlying = pd.read_sql(f"SELECT timestamp, open, high, low, close FROM {name}_daily", conn)
    # Load daily volatility
    df_vol = pd.read_sql(f"SELECT timestamp, close as vix FROM {vol_name}_daily", conn)
    
    # Load hourly underlying if table exists
    hourly_exists = False
    try:
        df_hourly = pd.read_sql(f"SELECT timestamp, open, high, low, close FROM {name}_hourly", conn)
        hourly_exists = not df_hourly.empty
    except Exception:
        df_hourly = pd.DataFrame()

    conn.close()

    # Convert timestamps to timezone-aware datetimes
    df_underlying["date"] = pd.to_datetime(df_underlying["timestamp"], unit="s", utc=True).dt.tz_convert("America/New_York")
    df_vol["date"] = pd.to_datetime(df_vol["timestamp"], unit="s", utc=True).dt.tz_convert("America/New_York")
    
    # Strip time from daily dates to merge on calendar day
    df_underlying["date_str"] = df_underlying["date"].dt.strftime("%Y-%m-%d")
    df_vol["date_str"] = df_vol["date"].dt.strftime("%Y-%m-%d")

    # Merge daily underlying and volatility on date
    df_merged = pd.merge(
        df_underlying[["date_str", "open", "high", "low", "close"]], 
        df_vol[["date_str", "vix"]], 
        on="date_str", 
        how="inner"
    )

    # Process hourly data to find the hourly prices if available
    dict_10_00 = {}
    dict_12_00 = {}
    dict_14_00 = {}
    dict_15_00 = {}
    dict_15_30 = {}
    
    if hourly_exists:
        df_hourly["datetime"] = pd.to_datetime(df_hourly["timestamp"], unit="s", utc=True).dt.tz_convert("America/New_York")
        df_hourly["date_str"] = df_hourly["datetime"].dt.strftime("%Y-%m-%d")
        df_hourly["hour"] = df_hourly["datetime"].dt.hour
        df_hourly["minute"] = df_hourly["datetime"].dt.minute
        
        # 10:00 AM (9:30 bar midpoint)
        df_930 = df_hourly[(df_hourly["hour"] == 9) & (df_hourly["minute"] == 30)]
        for _, row in df_930.iterrows():
            dict_10_00[row["date_str"]] = (row["open"] + row["close"]) / 2.0
            
        # 12:00 PM (11:30 bar midpoint)
        df_1130 = df_hourly[(df_hourly["hour"] == 11) & (df_hourly["minute"] == 30)]
        for _, row in df_1130.iterrows():
            dict_12_00[row["date_str"]] = (row["open"] + row["close"]) / 2.0
            
        # 2:00 PM (13:30 bar midpoint)
        df_1330 = df_hourly[(df_hourly["hour"] == 13) & (df_hourly["minute"] == 30)]
        for _, row in df_1330.iterrows():
            dict_14_00[row["date_str"]] = (row["open"] + row["close"]) / 2.0
            
        # 3:00 PM (14:30 bar midpoint)
        df_1430 = df_hourly[(df_hourly["hour"] == 14) & (df_hourly["minute"] == 30)]
        for _, row in df_1430.iterrows():
            dict_15_00[row["date_str"]] = (row["open"] + row["close"]) / 2.0
            
        # 3:30 PM (15:30 bar open)
        df_1530 = df_hourly[(df_hourly["hour"] == 15) & (df_hourly["minute"] == 30)]
        for _, row in df_1530.iterrows():
            dict_15_30[row["date_str"]] = row["open"]

    # Align columns
    prices_10_00 = []
    prices_12_00 = []
    prices_14_00 = []
    prices_15_00 = []
    prices_15_30 = []
    prices_16_00 = []
    data_sources = []
    
    for _, row in df_merged.iterrows():
        d_str = row["date_str"]
        daily_close = row["close"]
        daily_open = row["open"]
        
        # 4:00 PM price is the daily close
        prices_16_00.append(daily_close)
        
        # Try to use hourly data
        if hourly_exists and (d_str in dict_10_00 or d_str in dict_12_00 or d_str in dict_14_00 or d_str in dict_15_00 or d_str in dict_15_30):
            prices_10_00.append(dict_10_00.get(d_str, estimate_price_at_hour(daily_open, daily_close, 10.0)))
            prices_12_00.append(dict_12_00.get(d_str, estimate_price_at_hour(daily_open, daily_close, 12.0)))
            prices_14_00.append(dict_14_00.get(d_str, estimate_price_at_hour(daily_open, daily_close, 14.0)))
            prices_15_00.append(dict_15_00.get(d_str, estimate_price_at_hour(daily_open, daily_close, 15.0)))
            prices_15_30.append(dict_15_30.get(d_str, estimate_price_at_hour(daily_open, daily_close, 15.5)))
            data_sources.append("Hourly Bar (Actual)")
        else:
            # Fallback to linear interpolation
            prices_10_00.append(estimate_price_at_hour(daily_open, daily_close, 10.0))
            prices_12_00.append(estimate_price_at_hour(daily_open, daily_close, 12.0))
            prices_14_00.append(estimate_price_at_hour(daily_open, daily_close, 14.0))
            prices_15_00.append(estimate_price_at_hour(daily_open, daily_close, 15.0))
            prices_15_30.append(estimate_price_at_hour(daily_open, daily_close, 15.5))
            data_sources.append("Interpolated (Daily)")

    # Backward compatibility fields
    df_merged["spx_noon"] = prices_12_00
    df_merged["spx_close"] = prices_16_00

    df_merged["price_10_00"] = prices_10_00
    df_merged["price_12_00"] = prices_12_00
    df_merged["price_14_00"] = prices_14_00
    df_merged["price_15_00"] = prices_15_00
    df_merged["price_15_30"] = prices_15_30
    df_merged["price_16_00"] = prices_16_00
    df_merged["source"] = data_sources

    # Sort chronologically
    df_merged = df_merged.sort_values("date_str").reset_index(drop=True)
    return df_merged

if __name__ == "__main__":
    # Test fetch and loading
    process_and_align_data(force_refresh=True)
    df = get_backtest_data("^GSPC")
    print(f"Aligned Data Sample (total {len(df)} days):")
    print(df.tail(5))
