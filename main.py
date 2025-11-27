from kiteconnect import KiteConnect
import pandas as pd
from datetime import datetime, timedelta
import pytz
import math
from scipy.stats import norm
from scipy.optimize import brentq
import time

# ---------------- CONFIG ----------------
API_KEY = "39zuc69r4p0vecx6"
ACCESS_TOKEN = "TBVDhWGepvJ6xMnVwlalva6d6DCgmJXj"

kite = KiteConnect(api_key=API_KEY)
kite.set_access_token(ACCESS_TOKEN)

ist = pytz.timezone("Asia/Kolkata")

#------------ GENERATE STRIKE PRICES ----------------
def generate_strike_prices(spot, num_strikes=20, strike_gap=50):
    """Generate strike prices around spot (10 above + ATM + 10 below = 21 strikes)"""
    atm_strike = round(spot / strike_gap) * strike_gap
    strikes = []
    for i in range(-10, 11):  # -10 to +10 gives 21 strikes
        strikes.append(atm_strike + (i * strike_gap))
    return sorted(strikes)

# ---------------- FETCH LIVE OI DATA ----------------
def get_current_oi_data(option_tokens):
    """Fetch current OI for all options using quote API"""
    try:
        # Kite API allows fetching quotes for multiple instruments
        quotes = kite.quote(option_tokens)
        oi_data = {}
        for token, data in quotes.items():
            oi_data[token] = data.get('oi', 0)
        return oi_data
    except Exception as e:
        print(f"⚠️  Could not fetch OI data: {e}")
        return {}

# ---------------- FETCH MINUTE DATA ----------------
def fetch_minute_data_monthly_expiry():
    """
    Fetch MINUTE-BY-MINUTE data for NIFTY options and futures
    For MONTHLY EXPIRY only (current month)
    Format: For each strike -> CE first, then PE
    """
    
    # Date range: last 30 days
    end_date = ist.localize(datetime.now())
    start_date = end_date - timedelta(days=30)
    
    print(f"\n{'='*80}")
    print(f"🚀 NIFTY OPTIONS & FUTURES MINUTE DATA FETCHER (MONTHLY EXPIRY)")
    print(f"{'='*80}")
    print(f"📅 Period: {start_date.date()} to {end_date.date()}")
    print(f"⏱️  Interval: MINUTE candles (9:15 AM - 3:30 PM)")
    print(f"📊 Format: For each strike -> CE then PE (paired)")
    print(f"{'='*80}\n")
    
    all_rows = []
    r = 0.06
    
    try:
        # 1. Fetch NIFTY 50 SPOT minute data
        print("📊 Fetching NIFTY 50 SPOT minute data...")
        spot_data = kite.historical_data(
            instrument_token=256265,  # NIFTY 50
            from_date=start_date,
            to_date=end_date,
            interval="minute"
        )
        
        if not spot_data:
            print("❌ No SPOT data found")
            return pd.DataFrame()
        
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
        future_lot_size = ""  # default if not found
        if not futures.empty:
            futures["expiry"] = pd.to_datetime(futures["expiry"])
            futures = futures.sort_values("expiry")
            
            # Get MONTHLY expiry (typically last Thursday of current month)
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
            # FUTURE lot size
            future_lot_size = nearest_future.get("lot_size", "")
            
            print(f"✅ Using MONTHLY FUTURE: {future_symbol} (Expiry: {future_expiry.date()})")
            
            # Fetch FUTURE minute data
            print("📈 Fetching NIFTY FUTURE minute data...")
            future_data = kite.historical_data(
                instrument_token=future_token,
                from_date=start_date,
                to_date=end_date,
                interval="minute"
            )
            print(f"✅ Found {len(future_data):,} minute candles of FUTURE data")
            
            # Create dict for quick lookup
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
        
        # Get MONTHLY expiry options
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
        
        print(f"\n📊 Selected {len(sample_strikes)} strikes (10 below ATM + ATM + 10 above)")
        print(f"   Strike Range: {min(sample_strikes)} to {max(sample_strikes)}")
        
        # Fetch minute data for CE and PE - store as PAIRS per strike
        print(f"\n📊 Fetching OPTIONS minute data for {len(sample_strikes)} strikes...")
        
        # Store options data organized by strike
        strike_options = {}
        option_tokens_map = {}  # Map tokens to strike and type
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
                        # build date->candle map and sorted date list for next-candle lookup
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
        
        # Fetch current OI data for all options
        print(f"\n📊 Fetching current OI data for all options...")
        current_oi_data = get_current_oi_data(all_option_tokens)
        print(f"✅ Fetched OI for {len(current_oi_data)} options")
        
        # Helper: find next candle after dt in a sorted list
        def find_next_candle(sorted_dates, data_map, dt):
            # returns (next_dt, candle) or (None, None)
            for d in sorted_dates:
                if d > dt:
                    return d, data_map[d]
            return None, None
        
        # 4. Process minute-by-minute data with PROPER CE-PE PAIRING
        print(f"\n{'='*80}")
        print("Processing minute-by-minute data with CE-PE pairs...")
        print(f"{'='*80}\n")
        
        # Track previous values for filling gaps
        prev_future_data = {}
        prev_option_data = {}  # Track last known values per option (close/open/high/low)
        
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
            
            # Progress indicator
            if (idx + 1) % 5000 == 0:
                print(f"  Processed {idx + 1:,}/{len(spot_data):,} candles...")
            
            # Get FUTURE data for this minute (or use previous if missing)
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
            
            # Process each strike with CE-PE pairs
            for strike in sorted(sample_strikes):
                ce_info = strike_options[strike]["CE"]
                pe_info = strike_options[strike]["PE"]
                
                # ---------- CE ----------
                if ce_info:
                    ce_token = ce_info["token"]
                    ce_candle = ce_info["data"].get(dt)
                    
                    # If present, use it and save as prev
                    if ce_candle:
                        ce_open = ce_candle["open"]
                        ce_high = ce_candle["high"]
                        ce_low = ce_candle["low"]
                        ce_close = ce_candle["close"]
                        ce_volume = ce_candle["volume"]
                        # Store for gap filling
                        prev_option_data[f"{strike}_CE"] = {
                            "open": ce_open, "high": ce_high, "low": ce_low, 
                            "close": ce_close, "volume": ce_volume
                        }
                    else:
                        # Try to interpolate using previous and next
                        prev = prev_option_data.get(f"{strike}_CE")
                        next_dt, next_candle = find_next_candle(ce_info["sorted_dates"], ce_info["data"], dt)
                        if prev and next_candle:
                            # both prev and next exist -> average their closes
                            filled_close = round((prev["close"] + next_candle["close"]) / 2, 2)
                            ce_open = ce_high = ce_low = ce_close = filled_close
                            ce_volume = ""
                            prev_option_data[f"{strike}_CE"] = {
                                "open": ce_open, "high": ce_high, "low": ce_low, 
                                "close": ce_close, "volume": ce_volume
                            }
                        elif prev:
                            # only previous exists -> use previous close
                            filled_close = prev["close"]
                            ce_open = ce_high = ce_low = ce_close = filled_close
                            ce_volume = ""
                        elif next_candle:
                            # only next exists -> use next close
                            filled_close = next_candle["close"]
                            ce_open = ce_high = ce_low = ce_close = filled_close
                            ce_volume = ""
                            # also set prev for future
                            prev_option_data[f"{strike}_CE"] = {
                                "open": ce_open, "high": ce_high, "low": ce_low, 
                                "close": ce_close, "volume": ce_volume
                            }
                        else:
                            # no data at all
                            ce_open = ce_high = ce_low = ce_close = ce_volume = ""
                    
                    # Get OI from current quotes
                    ce_oi = current_oi_data.get(f"NFO:{ce_info['symbol']}", "")
                    
                    # Calculate Intrinsic Value
                    if ce_close != "":
                        ce_intrinsic = max(0, spot_close - strike)
                        ce_intrinsic = round(ce_intrinsic, 2)
                    else:
                        ce_intrinsic = ""
                    
                    all_rows.append({
                        "SYMBOL": ce_info["symbol"],
                        "DATE": date_only,
                        "TIME": time_str,
                        # SPOT columns
                        "SPOT_OPEN": round(spot_open, 2),
                        "SPOT_HIGH": round(spot_high, 2),
                        "SPOT_LOW": round(spot_low, 2),
                        "SPOT_CLOSE": round(spot_close, 2),
                        "SPOT_VOLUME": spot_volume,
                        # FUTURES columns
                        "FUTURES_EXPIRY": future_expiry.date() if future_expiry else "",
                        "FUTURES_OPEN": round(future_candle.get("open", 0), 2) if future_candle and future_candle.get("open") else "",
                        "FUTURES_HIGH": round(future_candle.get("high", 0), 2) if future_candle and future_candle.get("high") else "",
                        "FUTURES_LOW": round(future_candle.get("low", 0), 2) if future_candle and future_candle.get("low") else "",
                        "FUTURES_CLOSE": round(future_candle.get("close", 0), 2) if future_candle and future_candle.get("close") else "",
                        "FUTURES_OI": "",
                        "FUTURES_VOLUME": future_candle.get("volume", "") if future_candle else "",
                        "FUTURES_LOT_SIZE": future_lot_size,
                        # OPTION columns (NOTE: IV removed)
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
                
                # ---------- PE ----------
                if pe_info:
                    pe_token = pe_info["token"]
                    pe_candle = pe_info["data"].get(dt)
                    
                    # If present, use it and save as prev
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
                        # Try to interpolate using previous and next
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
                    
                    # Get OI from current quotes
                    pe_oi = current_oi_data.get(f"NFO:{pe_info['symbol']}", "")
                    
                    # Calculate Intrinsic Value
                    if pe_close != "":
                        pe_intrinsic = max(0, strike - spot_close)
                        pe_intrinsic = round(pe_intrinsic, 2)
                    else:
                        pe_intrinsic = ""
                    
                    all_rows.append({
                        "SYMBOL": pe_info["symbol"],
                        "DATE": date_only,
                        "TIME": time_str,
                        # SPOT columns
                        "SPOT_OPEN": round(spot_open, 2),
                        "SPOT_HIGH": round(spot_high, 2),
                        "SPOT_LOW": round(spot_low, 2),
                        "SPOT_CLOSE": round(spot_close, 2),
                        "SPOT_VOLUME": spot_volume,
                        # FUTURES columns
                        "FUTURES_EXPIRY": future_expiry.date() if future_expiry else "",
                        "FUTURES_OPEN": round(future_candle.get("open", 0), 2) if future_candle and future_candle.get("open") else "",
                        "FUTURES_HIGH": round(future_candle.get("high", 0), 2) if future_candle and future_candle.get("high") else "",
                        "FUTURES_LOW": round(future_candle.get("low", 0), 2) if future_candle and future_candle.get("low") else "",
                        "FUTURES_CLOSE": round(future_candle.get("close", 0), 2) if future_candle and future_candle.get("close") else "",
                        "FUTURES_OI": "",
                        "FUTURES_VOLUME": future_candle.get("volume", "") if future_candle else "",
                        "FUTURES_LOT_SIZE": future_lot_size,
                        # OPTION columns (NOTE: IV removed)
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
        
        # Convert to DataFrame
        df = pd.DataFrame(all_rows)
        
        # Reorder columns (IV removed; FUTURES_LOT_SIZE added)
        column_order = [
            "SYMBOL", "DATE", "TIME",
            "SPOT_OPEN", "SPOT_HIGH", "SPOT_LOW", "SPOT_CLOSE", "SPOT_VOLUME",
            "FUTURES_EXPIRY", "FUTURES_OPEN", "FUTURES_HIGH", "FUTURES_LOW", 
            "FUTURES_CLOSE", "FUTURES_OI", "FUTURES_VOLUME", "FUTURES_LOT_SIZE",
            "OPTION_EXPIRY", "OPTION_STRIKE", "OPTION_TYPE", "OPTION_LOT_SIZE",
            "OPTION_OI", "OPTION_INTRINSIC_VALUE",
            "OPTION_OPEN", "OPTION_HIGH", "OPTION_LOW", "OPTION_CLOSE"
        ]
        # some columns may be missing if empty dataset, guard reorder
        df = df[[c for c in column_order if c in df.columns]]
        
        # Save to CSV
        filename = "NIFTY_MONTHLY_OPTIONS_FUTURES_MINUTE_DATA.csv"
        df.to_csv(filename, index=False)
        
        print(f"\n{'='*80}")
        print(f"✅ SUCCESS!")
        print(f"{'='*80}")
        print(f"📊 Total Rows: {len(df):,}")
        print(f"📅 Date Range: {df['DATE'].min()} to {df['DATE'].max()}")
        print(f"⏱️  Total Minutes: {processed_count:,}")
        print(f"📈 Strikes: {len(sample_strikes)} (10 below + ATM + 10 above = 21 total)")
        print(f"   Format: Each minute has {len(sample_strikes) * 2} rows (CE + PE pairs)")
        print(f"💾 File: {filename}")
        print(f"📁 Expiry: {monthly_expiry.date()} (MONTHLY)")
        print(f"✅ OI: Fetched from current market quotes")
        print(f"✅ Intrinsic Value: Calculated")
        print(f"✅ Gaps: Filled with previous/next averaging where available")
        print(f"{'='*80}\n")
        
        # Show sample
        print("📋 Sample Data (first 12 rows):")
        print(df.head(12).to_string())
        
        return df
        
    except Exception as e:
        print(f"❌ Error: {e}")
        import traceback
        traceback.print_exc()
        return pd.DataFrame()

# ---------------- MAIN ----------------
if __name__ == "__main__":
    print("\n⚠️  MONTHLY EXPIRY OPTIONS DATA FETCHER")
    print("   - Fetches MONTHLY expiry options (last Thursday)")
    print("   - OI from current market quotes")
    print("   - Gaps filled with previous values")
    print("   - 21 strikes (10 below + ATM + 10 above)")
    print("\n⏳ Starting in 3 seconds...\n")
    time.sleep(3)
    
    df = fetch_minute_data_monthly_expiry()