from flask import Flask, request, jsonify, send_file
from flask_cors import CORS
from kiteconnect import KiteConnect
import pandas as pd
from datetime import datetime, timedelta
import pytz
import math
from scipy.stats import norm
from scipy.optimize import brentq
import time
import os
import numpy as np
from functools import wraps

app = Flask(__name__)
CORS(app)

# ---------------- CONFIG ----------------
API_KEY = "39zuc69r4p0vecx6"
API_SECRET = "izxwrgs0mvj4313i3cwo69yv040yktbk"
DATA_DIRECTORY = "./data"  # Directory where CSV files are stored

# Global KiteConnect instance
kite = None
access_token = None

ist = pytz.timezone("Asia/Kolkata")

# Ensure data directory exists
os.makedirs(DATA_DIRECTORY, exist_ok=True)

# ---------------- AUTHENTICATION MIDDLEWARE ----------------
def require_auth(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        global kite, access_token
        if not kite or not access_token:
            return jsonify({
                "status": "error",
                "message": "Not authenticated. Please login first using /api/login"
            }), 401
        return f(*args, **kwargs)
    return decorated_function

# ---------------- TECHNICAL INDICATORS ----------------
def calculate_sma(data, period=5):
    """Calculate Simple Moving Average"""
    if len(data) < period:
        return [None] * len(data)
    
    result = [None] * (period - 1)
    for i in range(period - 1, len(data)):
        window = data[i - period + 1:i + 1]
        result.append(round(sum(window) / period, 2))
    return result

def calculate_wma(data, period=5):
    """Calculate Weighted Moving Average"""
    if len(data) < period:
        return [None] * len(data)
    
    result = [None] * (period - 1)
    weights = list(range(1, period + 1))
    weight_sum = sum(weights)
    
    for i in range(period - 1, len(data)):
        window = data[i - period + 1:i + 1]
        wma = sum(w * p for w, p in zip(weights, window)) / weight_sum
        result.append(round(wma, 2))
    return result

def calculate_ema(data, period=5):
    """Calculate Exponential Moving Average"""
    if len(data) < period:
        return [None] * len(data)
    
    multiplier = 2 / (period + 1)
    result = [None] * (period - 1)
    
    # First EMA is SMA
    sma = sum(data[:period]) / period
    result.append(round(sma, 2))
    
    # Calculate EMA for remaining periods
    ema = sma
    for i in range(period, len(data)):
        ema = (data[i] * multiplier) + (ema * (1 - multiplier))
        result.append(round(ema, 2))
    
    return result

def calculate_std_dev(data, period=5):
    """Calculate Standard Deviation"""
    if len(data) < period:
        return [None] * len(data), [None] * len(data), [None] * len(data)
    
    sma_values = calculate_sma(data, period)
    variance_list = [None] * (period - 1)
    std_dev_list = [None] * (period - 1)
    
    for i in range(period - 1, len(data)):
        window = data[i - period + 1:i + 1]
        mean = sma_values[i]
        if mean is not None:
            variance = sum((x - mean) ** 2 for x in window) / period
            std_dev = math.sqrt(variance)
            variance_list.append(round(variance, 2))
            std_dev_list.append(round(std_dev, 2))
        else:
            variance_list.append(None)
            std_dev_list.append(None)
    
    return sma_values, variance_list, std_dev_list

def calculate_rsi(data, period=14):
    """Calculate Relative Strength Index"""
    if len(data) < period + 1:
        return [None] * len(data)
    
    gains = []
    losses = []
    
    # Calculate gains and losses
    for i in range(1, len(data)):
        change = data[i] - data[i - 1]
        if change > 0:
            gains.append(change)
            losses.append(0)
        else:
            gains.append(0)
            losses.append(abs(change))
    
    result = [None]  # First value has no gain/loss
    
    if len(gains) < period:
        return [None] * len(data)
    
    # Calculate initial average gain/loss
    avg_gain = sum(gains[:period]) / period
    avg_loss = sum(losses[:period]) / period
    
    # Calculate RSI for initial period
    if avg_loss == 0:
        rsi = 100
    else:
        rs = avg_gain / avg_loss
        rsi = 100 - (100 / (1 + rs))
    
    result.extend([None] * (period - 1))
    result.append(round(rsi, 2))
    
    # Calculate RSI for remaining periods using smoothed averages
    for i in range(period, len(gains)):
        avg_gain = (avg_gain * (period - 1) + gains[i]) / period
        avg_loss = (avg_loss * (period - 1) + losses[i]) / period
        
        if avg_loss == 0:
            rsi = 100
        else:
            rs = avg_gain / avg_loss
            rsi = 100 - (100 / (1 + rs))
        
        result.append(round(rsi, 2))
    
    return result

def calculate_atr(df, period=14):
    """Calculate Average True Range"""
    if len(df) < period + 1:
        return [None] * len(df)
    
    true_ranges = []
    
    for i in range(1, len(df)):
        high = df.iloc[i]['OPTION_HIGH']
        low = df.iloc[i]['OPTION_LOW']
        prev_close = df.iloc[i - 1]['OPTION_CLOSE']
        
        # Handle missing values
        if pd.isna(high) or pd.isna(low) or pd.isna(prev_close):
            true_ranges.append(None)
            continue
        
        tr1 = high - low
        tr2 = abs(high - prev_close)
        tr3 = abs(low - prev_close)
        
        true_range = max(tr1, tr2, tr3)
        true_ranges.append(true_range)
    
    result = [None]  # First value has no previous close
    
    if len([tr for tr in true_ranges if tr is not None]) < period:
        return [None] * len(df)
    
    # Calculate initial ATR
    valid_trs = [tr for tr in true_ranges[:period] if tr is not None]
    if len(valid_trs) >= period:
        atr = sum(valid_trs[:period]) / period
        result.extend([None] * (period - 1))
        result.append(round(atr, 2))
        
        # Calculate smoothed ATR
        for i in range(period, len(true_ranges)):
            if true_ranges[i] is not None:
                atr = (atr * (period - 1) + true_ranges[i]) / period
                result.append(round(atr, 2))
            else:
                result.append(None)
    else:
        result.extend([None] * len(true_ranges))
    
    return result

# ---------------- STRIKE PRICE GENERATION ----------------
def generate_strike_prices(spot, num_strikes=20, strike_gap=50):
    """Generate strike prices around spot"""
    atm_strike = round(spot / strike_gap) * strike_gap
    strikes = []
    for i in range(-10, 11):  # -10 to +10 gives 21 strikes
        strikes.append(atm_strike + (i * strike_gap))
    return sorted(strikes)

# ---------------- OI DATA FETCHING ----------------
def get_current_oi_data(option_tokens):
    """Fetch current OI for all options using quote API"""
    try:
        quotes = kite.quote(option_tokens)
        oi_data = {}
        for token, data in quotes.items():
            oi_data[token] = data.get('oi', 0)
        return oi_data
    except Exception as e:
        print(f"⚠️  Could not fetch OI data: {e}")
        return {}

# ---------------- MAIN DATA FETCHING ----------------
def fetch_minute_data_monthly_expiry():
    """Fetch MINUTE-BY-MINUTE data for NIFTY options and futures"""
    
    end_date = ist.localize(datetime.now())
    start_date = end_date - timedelta(days=30)
    
    print(f"\n{'='*80}")
    print(f"🚀 NIFTY OPTIONS & FUTURES MINUTE DATA FETCHER (MONTHLY EXPIRY)")
    print(f"{'='*80}")
    print(f"📅 Period: {start_date.date()} to {end_date.date()}")
    print(f"⏱️  Interval: MINUTE candles")
    print(f"{'='*80}\n")
    
    all_rows = []
    
    try:
        # 1. Fetch NIFTY 50 SPOT minute data
        print("📊 Fetching NIFTY 50 SPOT minute data...")
        spot_data = kite.historical_data(
            instrument_token=256265,
            from_date=start_date,
            to_date=end_date,
            interval="minute"
        )
        
        if not spot_data:
            return None, "No SPOT data found"
        
        print(f"✅ Found {len(spot_data):,} minute candles of SPOT data")
        
        # 2. Get NIFTY FUTURES instrument
        print("\n📦 Fetching NIFTY FUTURES instrument...")
        instruments = kite.instruments("NFO")
        df_inst = pd.DataFrame(instruments)
        
        futures = df_inst[
            (df_inst["name"] == "NIFTY") & 
            (df_inst["instrument_type"] == "FUT")
        ].copy()
        
        future_data_dict = {}
        future_lot_size = ""
        
        if not futures.empty:
            futures["expiry"] = pd.to_datetime(futures["expiry"])
            futures = futures.sort_values("expiry")
            
            current_month = datetime.now().month
            current_year = datetime.now().year
            monthly_futures = futures[
                (futures["expiry"].dt.month == current_month) &
                (futures["expiry"].dt.year == current_year)
            ]
            
            if monthly_futures.empty:
                nearest_future = futures.iloc[0]
            else:
                nearest_future = monthly_futures.iloc[-1]
            
            future_token = nearest_future["instrument_token"]
            future_expiry = nearest_future["expiry"]
            future_symbol = nearest_future["tradingsymbol"]
            future_lot_size = nearest_future.get("lot_size", "")
            
            print(f"✅ Using MONTHLY FUTURE: {future_symbol} (Expiry: {future_expiry.date()})")
            
            print("📈 Fetching NIFTY FUTURE minute data...")
            future_data = kite.historical_data(
                instrument_token=future_token,
                from_date=start_date,
                to_date=end_date,
                interval="minute"
            )
            print(f"✅ Found {len(future_data):,} minute candles of FUTURE data")
            
            future_data_dict = {f["date"]: f for f in future_data}
        else:
            print("⚠️ No FUTURES found")
            future_expiry = None
            future_symbol = ""
            future_lot_size = ""
        
        # 3. Get MONTHLY OPTIONS instruments
        print("\n📦 Fetching NIFTY MONTHLY OPTIONS instruments...")
        options = df_inst[
            (df_inst["name"] == "NIFTY") & 
            (df_inst["instrument_type"].isin(["CE", "PE"]))
        ].copy()
        options["expiry"] = pd.to_datetime(options["expiry"])
        
        current_month = datetime.now().month
        current_year = datetime.now().year
        monthly_options = options[
            (options["expiry"].dt.month == current_month) &
            (options["expiry"].dt.year == current_year)
        ]
        
        if monthly_options.empty:
            monthly_expiry = options["expiry"].min()
            options_monthly = options[options["expiry"] == monthly_expiry]
        else:
            monthly_expiry = monthly_options["expiry"].max()
            options_monthly = monthly_options[monthly_options["expiry"] == monthly_expiry]
        
        print(f"✅ Found {len(options_monthly)} MONTHLY options with expiry: {monthly_expiry.date()}")
        
        # Get current spot for strike selection
        current_spot = spot_data[-1]["close"]
        sample_strikes = generate_strike_prices(current_spot, num_strikes=20, strike_gap=50)
        
        print(f"\n📊 Selected {len(sample_strikes)} strikes around ATM")
        print(f"   Current Spot: {current_spot}")
        print(f"   Strike Range: {min(sample_strikes)} to {max(sample_strikes)}")
        
        # Fetch minute data for options
        print(f"\n📊 Fetching OPTIONS minute data for {len(sample_strikes)} strikes...")
        
        strike_options = {}
        option_tokens_map = {}
        all_option_tokens = []
        
        count = 0
        for strike in sample_strikes:
            strike_options[strike] = {"CE": None, "PE": None}
            
            # Fetch CE
            ce_opt = options_monthly[
                (options_monthly["strike"] == strike) & 
                (options_monthly["instrument_type"] == "CE")
            ]
            
            if not ce_opt.empty:
                ce_opt = ce_opt.iloc[0]
                try:
                    print(f"  Fetching {ce_opt['tradingsymbol']} (CE)...")
                    
                    ce_hist = kite.historical_data(
                        instrument_token=ce_opt["instrument_token"],
                        from_date=start_date,
                        to_date=end_date,
                        interval="minute"
                    )
                    
                    if ce_hist:
                        ce_map = {d["date"]: d for d in ce_hist}
                        ce_sorted_dates = sorted(ce_map.keys())
                        strike_options[strike]["CE"] = {
                            "data": ce_map,
                            "sorted_dates": ce_sorted_dates,
                            "symbol": ce_opt["tradingsymbol"],
                            "expiry": ce_opt["expiry"],
                            "lot_size": ce_opt.get("lot_size", ""),
                            "token": ce_opt["instrument_token"]
                        }
                        all_option_tokens.append(f"NFO:{ce_opt['tradingsymbol']}")
                        option_tokens_map[ce_opt["instrument_token"]] = (strike, "CE")
                        count += 1
                        print(f"    ✅ {len(ce_hist):,} candles")
                    
                    time.sleep(0.3)
                    
                except Exception as e:
                    print(f"    ❌ Error: {e}")
            
            # Fetch PE
            pe_opt = options_monthly[
                (options_monthly["strike"] == strike) & 
                (options_monthly["instrument_type"] == "PE")
            ]
            
            if not pe_opt.empty:
                pe_opt = pe_opt.iloc[0]
                try:
                    print(f"  Fetching {pe_opt['tradingsymbol']} (PE)...")
                    
                    pe_hist = kite.historical_data(
                        instrument_token=pe_opt["instrument_token"],
                        from_date=start_date,
                        to_date=end_date,
                        interval="minute"
                    )
                    
                    if pe_hist:
                        pe_map = {d["date"]: d for d in pe_hist}
                        pe_sorted_dates = sorted(pe_map.keys())
                        strike_options[strike]["PE"] = {
                            "data": pe_map,
                            "sorted_dates": pe_sorted_dates,
                            "symbol": pe_opt["tradingsymbol"],
                            "expiry": pe_opt["expiry"],
                            "lot_size": pe_opt.get("lot_size", ""),
                            "token": pe_opt["instrument_token"]
                        }
                        all_option_tokens.append(f"NFO:{pe_opt['tradingsymbol']}")
                        option_tokens_map[pe_opt["instrument_token"]] = (strike, "PE")
                        count += 1
                        print(f"    ✅ {len(pe_hist):,} candles")
                    
                    time.sleep(0.3)
                    
                except Exception as e:
                    print(f"    ❌ Error: {e}")
        
        print(f"\n✅ Fetched minute data for {count} options")
        
        # Fetch current OI data
        print(f"\n📊 Fetching current OI data...")
        current_oi_data = get_current_oi_data(all_option_tokens)
        print(f"✅ Fetched OI for {len(current_oi_data)} options")
        
        # Helper function
        def find_next_candle(sorted_dates, data_map, dt):
            for d in sorted_dates:
                if d > dt:
                    return d, data_map[d]
            return None, None
        
        # Process minute data
        print(f"\n{'='*80}")
        print("Processing minute-by-minute data...")
        print(f"{'='*80}\n")
        
        prev_future_data = {}
        prev_option_data = {}
        
        processed_count = 0
        for idx, minute_candle in enumerate(spot_data):
            dt = minute_candle["date"]
            date_only = dt.date()
            time_str = dt.strftime("%H:%M:%S")
            
            spot_open = minute_candle["open"]
            spot_high = minute_candle["high"]
            spot_low = minute_candle["low"]
            spot_close = minute_candle["close"]
            spot_volume = minute_candle["volume"]
            
            if (idx + 1) % 5000 == 0:
                print(f"  Processed {idx + 1:,}/{len(spot_data):,} candles...")
            
            # Get future data
            future_candle = future_data_dict.get(dt)
            if future_candle:
                prev_future_data = future_candle
            else:
                future_candle = prev_future_data
            
            # Calculate time to expiry
            monthly_expiry_aware = monthly_expiry
            if monthly_expiry.tzinfo is None:
                monthly_expiry_aware = ist.localize(datetime.combine(monthly_expiry.date(), datetime.min.time()))
            
            t = (monthly_expiry_aware - dt).total_seconds() / (365 * 24 * 3600)
            if t <= 0:
                t = 0.01
            
            # Process each strike
            for strike in sorted(sample_strikes):
                ce_info = strike_options[strike]["CE"]
                pe_info = strike_options[strike]["PE"]
                
                # Process CE
                if ce_info:
                    ce_candle = ce_info["data"].get(dt)
                    
                    if ce_candle:
                        ce_open = ce_candle["open"]
                        ce_high = ce_candle["high"]
                        ce_low = ce_candle["low"]
                        ce_close = ce_candle["close"]
                        ce_volume = ce_candle["volume"]
                        prev_option_data[f"{strike}_CE"] = {
                            "open": ce_open, "high": ce_high, "low": ce_low,
                            "close": ce_close, "volume": ce_volume
                        }
                    else:
                        prev = prev_option_data.get(f"{strike}_CE")
                        next_dt, next_candle = find_next_candle(ce_info["sorted_dates"], ce_info["data"], dt)
                        if prev and next_candle:
                            filled_close = round((prev["close"] + next_candle["close"]) / 2, 2)
                            ce_open = ce_high = ce_low = ce_close = filled_close
                            ce_volume = ""
                            prev_option_data[f"{strike}_CE"] = {
                                "open": ce_open, "high": ce_high, "low": ce_low,
                                "close": ce_close, "volume": ce_volume
                            }
                        elif prev:
                            filled_close = prev["close"]
                            ce_open = ce_high = ce_low = ce_close = filled_close
                            ce_volume = ""
                        elif next_candle:
                            filled_close = next_candle["close"]
                            ce_open = ce_high = ce_low = ce_close = filled_close
                            ce_volume = ""
                            prev_option_data[f"{strike}_CE"] = {
                                "open": ce_open, "high": ce_high, "low": ce_low,
                                "close": ce_close, "volume": ce_volume
                            }
                        else:
                            ce_open = ce_high = ce_low = ce_close = ce_volume = ""
                    
                    ce_oi = current_oi_data.get(f"NFO:{ce_info['symbol']}", "")
                    
                    if ce_close != "":
                        ce_intrinsic = max(0, spot_close - strike)
                        ce_intrinsic = round(ce_intrinsic, 2)
                    else:
                        ce_intrinsic = ""
                    
                    all_rows.append({
                        "SYMBOL": ce_info["symbol"],
                        "DATE": date_only,
                        "TIME": time_str,
                        "SPOT_OPEN": round(spot_open, 2),
                        "SPOT_HIGH": round(spot_high, 2),
                        "SPOT_LOW": round(spot_low, 2),
                        "SPOT_CLOSE": round(spot_close, 2),
                        "SPOT_VOLUME": spot_volume,
                        "FUTURES_EXPIRY": future_expiry.date() if future_expiry else "",
                        "FUTURES_OPEN": round(future_candle.get("open", 0), 2) if future_candle and future_candle.get("open") else "",
                        "FUTURES_HIGH": round(future_candle.get("high", 0), 2) if future_candle and future_candle.get("high") else "",
                        "FUTURES_LOW": round(future_candle.get("low", 0), 2) if future_candle and future_candle.get("low") else "",
                        "FUTURES_CLOSE": round(future_candle.get("close", 0), 2) if future_candle and future_candle.get("close") else "",
                        "FUTURES_OI": "",
                        "FUTURES_VOLUME": future_candle.get("volume", "") if future_candle else "",
                        "FUTURES_LOT_SIZE": future_lot_size,
                        "OPTION_EXPIRY": ce_info["expiry"].date(),
                        "OPTION_STRIKE": int(strike),
                        "OPTION_TYPE": "CE",
                        "OPTION_LOT_SIZE": ce_info["lot_size"],
                        "OPTION_OI": ce_oi,
                        "OPTION_INTRINSIC_VALUE": ce_intrinsic,
                        "OPTION_OPEN": round(ce_open, 2) if ce_open != "" else "",
                        "OPTION_HIGH": round(ce_high, 2) if ce_high != "" else "",
                        "OPTION_LOW": round(ce_low, 2) if ce_low != "" else "",
                        "OPTION_CLOSE": round(ce_close, 2) if ce_close != "" else ""
                    })
                
                # Process PE
                if pe_info:
                    pe_candle = pe_info["data"].get(dt)
                    
                    if pe_candle:
                        pe_open = pe_candle["open"]
                        pe_high = pe_candle["high"]
                        pe_low = pe_candle["low"]
                        pe_close = pe_candle["close"]
                        pe_volume = pe_candle["volume"]
                        prev_option_data[f"{strike}_PE"] = {
                            "open": pe_open, "high": pe_high, "low": pe_low,
                            "close": pe_close, "volume": pe_volume
                        }
                    else:
                        prev = prev_option_data.get(f"{strike}_PE")
                        next_dt, next_candle = find_next_candle(pe_info["sorted_dates"], pe_info["data"], dt)
                        if prev and next_candle:
                            filled_close = round((prev["close"] + next_candle["close"]) / 2, 2)
                            pe_open = pe_high = pe_low = pe_close = filled_close
                            pe_volume = ""
                            prev_option_data[f"{strike}_PE"] = {
                                "open": pe_open, "high": pe_high, "low": pe_low,
                                "close": pe_close, "volume": pe_volume
                            }
                        elif prev:
                            filled_close = prev["close"]
                            pe_open = pe_high = pe_low = pe_close = filled_close
                            pe_volume = ""
                        elif next_candle:
                            filled_close = next_candle["close"]
                            pe_open = pe_high = pe_low = pe_close = filled_close
                            pe_volume = ""
                            prev_option_data[f"{strike}_PE"] = {
                                "open": pe_open, "high": pe_high, "low": pe_low,
                                "close": pe_close, "volume": pe_volume
                            }
                        else:
                            pe_open = pe_high = pe_low = pe_close = pe_volume = ""
                    
                    pe_oi = current_oi_data.get(f"NFO:{pe_info['symbol']}", "")
                    
                    if pe_close != "":
                        pe_intrinsic = max(0, strike - spot_close)
                        pe_intrinsic = round(pe_intrinsic, 2)
                    else:
                        pe_intrinsic = ""
                    
                    all_rows.append({
                        "SYMBOL": pe_info["symbol"],
                        "DATE": date_only,
                        "TIME": time_str,
                        "SPOT_OPEN": round(spot_open, 2),
                        "SPOT_HIGH": round(spot_high, 2),
                        "SPOT_LOW": round(spot_low, 2),
                        "SPOT_CLOSE": round(spot_close, 2),
                        "SPOT_VOLUME": spot_volume,
                        "FUTURES_EXPIRY": future_expiry.date() if future_expiry else "",
                        "FUTURES_OPEN": round(future_candle.get("open", 0), 2) if future_candle and future_candle.get("open") else "",
                        "FUTURES_HIGH": round(future_candle.get("high", 0), 2) if future_candle and future_candle.get("high") else "",
                        "FUTURES_LOW": round(future_candle.get("low", 0), 2) if future_candle and future_candle.get("low") else "",
                        "FUTURES_CLOSE": round(future_candle.get("close", 0), 2) if future_candle and future_candle.get("close") else "",
                        "FUTURES_OI": "",
                        "FUTURES_VOLUME": future_candle.get("volume", "") if future_candle else "",
                        "FUTURES_LOT_SIZE": future_lot_size,
                        "OPTION_EXPIRY": pe_info["expiry"].date(),
                        "OPTION_STRIKE": int(strike),
                        "OPTION_TYPE": "PE",
                        "OPTION_LOT_SIZE": pe_info["lot_size"],
                        "OPTION_OI": pe_oi,
                        "OPTION_INTRINSIC_VALUE": pe_intrinsic,
                        "OPTION_OPEN": round(pe_open, 2) if pe_open != "" else "",
                        "OPTION_HIGH": round(pe_high, 2) if pe_high != "" else "",
                        "OPTION_LOW": round(pe_low, 2) if pe_low != "" else "",
                        "OPTION_CLOSE": round(pe_close, 2) if pe_close != "" else ""
                    })
            
            processed_count += 1
        
        print(f"\n✅ Processed all {processed_count:,} minutes")
        
        df = pd.DataFrame(all_rows)
        
        column_order = [
            "SYMBOL", "DATE", "TIME",
            "SPOT_OPEN", "SPOT_HIGH", "SPOT_LOW", "SPOT_CLOSE", "SPOT_VOLUME",
            "FUTURES_EXPIRY", "FUTURES_OPEN", "FUTURES_HIGH", "FUTURES_LOW",
            "FUTURES_CLOSE", "FUTURES_OI", "FUTURES_VOLUME", "FUTURES_LOT_SIZE",
            "OPTION_EXPIRY", "OPTION_STRIKE", "OPTION_TYPE", "OPTION_LOT_SIZE",
            "OPTION_OI", "OPTION_INTRINSIC_VALUE",
            "OPTION_OPEN", "OPTION_HIGH", "OPTION_LOW", "OPTION_CLOSE"
        ]
        df = df[[c for c in column_order if c in df.columns]]
        
        filename = os.path.join(DATA_DIRECTORY, "NIFTY_MONTHLY_OPTIONS_MINUTE_DATA.csv")
        df.to_csv(filename, index=False)
        print(f"\n{'='*80}")
        print(f"📁 CSV saved: {filename}")
        print(f"📊 Total rows: {len(df):,}")
        print(f"{'='*80}\n")
        
        return df, filename
    
    except Exception as e:
        print(f"❌ Error: {e}")
        import traceback
        traceback.print_exc()
        return None, str(e)

# ---------------- INDICATOR CALCULATION API ----------------
@app.route('/api/login', methods=['POST'])
def login():
    """Generate login URL for Kite Connect"""
    global kite
    try:
        kite = KiteConnect(api_key=API_KEY)
        login_url = kite.login_url()
        return jsonify({
            "status": "success",
            "login_url": login_url
        })
    except Exception as e:
        return jsonify({
            "status": "error",
            "message": str(e)
        }), 500

@app.route('/api/auth', methods=['GET'])
def auth():
    """Handle authentication callback"""
    global kite, access_token
    try:
        request_token = request.args.get('request_token')
        if not request_token:
            return jsonify({
                "status": "error",
                "message": "request_token not provided"
            }), 400
        
        data = kite.generate_session(request_token, api_secret=API_SECRET)
        access_token = data["access_token"]
        kite.set_access_token(access_token)
        
        return jsonify({
            "status": "success",
            "message": "Authentication successful",
            "access_token": access_token
        })
    except Exception as e:
        return jsonify({
            "status": "error",
            "message": str(e)
        }), 500

@app.route('/api/fetch-data', methods=['POST'])
@require_auth
def fetch_data():
    """Fetch minute-by-minute NIFTY options data"""
    try:
        print("📥 Received request to fetch data...")
        df, result = fetch_minute_data_monthly_expiry()
        
        if df is None:
            return jsonify({
                "status": "error",
                "message": result
            }), 500
        
        return jsonify({
            "status": "success",
            "message": f"Data fetched and saved successfully",
            "rows": len(df),
            "file": result,
            "columns": list(df.columns)
        })
    except Exception as e:
        return jsonify({
            "status": "error",
            "message": str(e)
        }), 500

@app.route('/api/download', methods=['GET'])
@require_auth
def download():
    """Download the CSV file"""
    try:
        filename = os.path.join(DATA_DIRECTORY, "NIFTY_MONTHLY_OPTIONS_MINUTE_DATA.csv")
        if not os.path.exists(filename):
            return jsonify({
                "status": "error",
                "message": "File not found"
            }), 404
        
        return send_file(filename, as_attachment=True, download_name="NIFTY_MONTHLY_OPTIONS_MINUTE_DATA.csv")
    except Exception as e:
        return jsonify({
            "status": "error",
            "message": str(e)
        }), 500

@app.route('/api/indicators', methods=['POST'])
@require_auth
def calculate_indicators():
    """Calculate technical indicators for uploaded CSV"""
    try:
        if 'file' not in request.files:
            return jsonify({
                "status": "error",
                "message": "No file uploaded"
            }), 400
        
        file = request.files['file']
        if file.filename == '':
            return jsonify({
                "status": "error",
                "message": "No file selected"
            }), 400
        
        df = pd.read_csv(file)
        indicator_type = request.form.get('indicator', 'SMA')
        period = int(request.form.get('period', 5))
        price_column = request.form.get('column', 'OPTION_CLOSE')
        
        if price_column not in df.columns:
            return jsonify({
                "status": "error",
                "message": f"Column '{price_column}' not found in CSV"
            }), 400
        
        prices = df[price_column].dropna().astype(float).tolist()
        
        if indicator_type == 'SMA':
            result = calculate_sma(prices, period)
        elif indicator_type == 'WMA':
            result = calculate_wma(prices, period)
        elif indicator_type == 'EMA':
            result = calculate_ema(prices, period)
        elif indicator_type == 'RSI':
            result = calculate_rsi(prices, period)
        elif indicator_type == 'STD_DEV':
            sma, variance, std_dev = calculate_std_dev(prices, period)
            df['SMA'] = sma
            df['VARIANCE'] = variance
            df['STD_DEV'] = std_dev
            
            output_file = os.path.join(DATA_DIRECTORY, f"indicators_{indicator_type}.csv")
            df.to_csv(output_file, index=False)
            
            return jsonify({
                "status": "success",
                "indicator": indicator_type,
                "period": period,
                "file": output_file,
                "message": "Indicators calculated successfully"
            })
        elif indicator_type == 'ATR':
            result = calculate_atr(df, period)
        else:
            return jsonify({
                "status": "error",
                "message": f"Unknown indicator: {indicator_type}"
            }), 400
        
        df[indicator_type] = result
        
        output_file = os.path.join(DATA_DIRECTORY, f"indicators_{indicator_type}.csv")
        df.to_csv(output_file, index=False)
        
        return jsonify({
            "status": "success",
            "indicator": indicator_type,
            "period": period,
            "file": output_file,
            "message": "Indicators calculated successfully"
        })
    
    except Exception as e:
        return jsonify({
            "status": "error",
            "message": str(e)
        }), 500

@app.route('/api/health', methods=['GET'])
def health():
    """Health check endpoint"""
    return jsonify({
        "status": "healthy",
        "service": "NIFTY Options Data Fetcher"
    })

if __name__ == '__main__':
    app.run(debug=True, host='0.0.0.0', port=5000)