import os
import logging
from fastapi import FastAPI, Request, HTTPException
from fastapi.responses import HTMLResponse, FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from datetime import datetime
from dotenv import load_dotenv

# Load environment variables
load_dotenv()

# Setup logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Import local modules
from data_manager import get_backtest_data, process_and_align_data
from backtester import SPXIronCondorBacktester

app = FastAPI(title="SPX Iron Condor Backtester")

# Get paths
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
STATIC_DIR = os.path.join(BASE_DIR, "static")
TEMPLATES_DIR = os.path.join(BASE_DIR, "templates")

# Create static directories if they don't exist
os.makedirs(os.path.join(STATIC_DIR, "css"), exist_ok=True)
os.makedirs(os.path.join(STATIC_DIR, "js"), exist_ok=True)
os.makedirs(TEMPLATES_DIR, exist_ok=True)

# Mount static files
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

# Shared aligned data cache in memory to avoid reading DB on every API call
DATA_CACHE = {}

def get_cached_data(symbol="^GSPC"):
    global DATA_CACHE
    if symbol not in DATA_CACHE:
        logger.info(f"Loading market data cache for {symbol}...")
        DATA_CACHE[symbol] = get_backtest_data(symbol)
    return DATA_CACHE[symbol]

class BacktestRequest(BaseModel):
    start_date: str = Field(..., description="Start date (YYYY-MM-DD)")
    end_date: str = Field(..., description="End date (YYYY-MM-DD)")
    underlying_symbol: str = Field("^GSPC", description="Underlying symbol (e.g. ^GSPC)")
    entry_time: str = Field("12:00", description="Entry time (e.g. 12:00)")
    exit_time: str = Field("16:00", description="Exit time (e.g. 16:00)")
    take_profit: float = Field(50.0, ge=0.0, le=100.0, description="Take profit target percent (0-100)")
    stop_loss: float = Field(3.0, ge=0.0, le=10.0, description="Stop loss multiplier of credit (e.g. 3.0x)")
    short_delta: float = Field(0.10, ge=0.01, le=0.50, description="Short delta (e.g. 0.10)")
    wing_width: float = Field(10.0, ge=1.0, le=100.0, description="Wing width in points (e.g. 10.0)")
    slippage: float = Field(0.10, ge=0.0, le=5.0, description="Slippage per contract leg (e.g. 0.10)")
    initial_capital: float = Field(100000.0, ge=1000.0, description="Starting capital")
    position_sizing: str = Field("capital_pct", description="'capital_pct' or 'fixed'")
    sizing_val: float = Field(10.0, ge=0.01, description="Percentage of capital or number of contracts")
    volatility_multiplier: float = Field(1.5, ge=0.5, le=3.0, description="VIX multiplier for 0DTE options")
    risk_free_rate: float = Field(0.04, ge=0.0, le=0.20, description="Risk free rate (e.g. 0.04)")

@app.on_event("startup")
async def startup_event():
    # Make sure database is initialized on startup
    logger.info("Initializing database on startup...")
    process_and_align_data(force_refresh=False)
    # Warm cache for all symbols
    for symbol in ["^GSPC", "^NDX", "^RUT"]:
        try:
            get_cached_data(symbol)
        except Exception as e:
            logger.error(f"Failed to pre-warm cache for {symbol}: {e}")

@app.get("/", response_class=HTMLResponse)
async def serve_index():
    index_path = os.path.join(TEMPLATES_DIR, "index.html")
    if os.path.exists(index_path):
        return FileResponse(index_path)
    raise HTTPException(status_code=404, detail="Frontend index.html not found.")

@app.get("/api/dates")
async def get_available_dates(symbol: str = "^GSPC"):
    try:
        df = get_cached_data(symbol)
        if df.empty:
            return {"min_date": None, "max_date": None}
        return {
            "min_date": df["date_str"].min(),
            "max_date": df["date_str"].max()
        }
    except Exception as e:
        logger.error(f"Error getting dates for {symbol}: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/backtest")
async def run_backtest(req: BacktestRequest):
    try:
        df = get_cached_data(req.underlying_symbol)
        tester = SPXIronCondorBacktester(df)
        
        results = tester.run(
            start_date_str=req.start_date,
            end_date_str=req.end_date,
            entry_time=req.entry_time,
            exit_time=req.exit_time,
            take_profit=req.take_profit,
            stop_loss=req.stop_loss,
            short_delta=req.short_delta,
            wing_width=req.wing_width,
            slippage=req.slippage,
            initial_capital=req.initial_capital,
            position_sizing=req.position_sizing,
            sizing_val=req.sizing_val,
            volatility_multiplier=req.volatility_multiplier,
            risk_free_rate=req.risk_free_rate
        )
        
        if "error" in results:
            raise HTTPException(status_code=400, detail=results["error"])
            
        return results
    except HTTPException as he:
        raise he
    except Exception as e:
        logger.error(f"Error running backtest: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/refresh-data")
async def refresh_data(provider: str = "yahoo"):
    global DATA_CACHE
    try:
        logger.info(f"Forcing data refresh from {provider}...")
        success = process_and_align_data(force_refresh=True, provider=provider)
        if not success:
            raise HTTPException(status_code=500, detail="Data refresh failed.")
        
        # Clear cache and reload
        DATA_CACHE = {}
        for symbol in ["^GSPC", "^NDX", "^RUT"]:
            try:
                get_cached_data(symbol)
            except Exception as e:
                logger.error(f"Failed to refresh cache for {symbol}: {e}")
            
        # Return summary info for default symbol
        df = get_cached_data("^GSPC")
        return {
            "status": "success", 
            "provider": provider,
            "min_date": df["date_str"].min(),
            "max_date": df["date_str"].max(),
            "total_days": len(df)
        }
    except Exception as e:
        logger.error(f"Error refreshing data: {e}")
        raise HTTPException(status_code=500, detail=str(e))
