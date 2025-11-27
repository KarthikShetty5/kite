import pandas as pd

def create_multi_tf(input_file, tf_minutes=5):

    df = pd.read_csv(input_file)

    # Combine date + time
    df["DATETIME"] = pd.to_datetime(df["DATE"] + " " + df["TIME"])
    df = df.sort_values(["OPTION_STRIKE", "OPTION_TYPE", "DATETIME"])

    # Create bucket
    df["BUCKET"] = df["DATETIME"].dt.floor(f"{tf_minutes}min") + pd.Timedelta(minutes=tf_minutes)

    # OHLC mapping
    ohlc = {
        "SPOT_OPEN": "first",
        "SPOT_HIGH": "max",
        "SPOT_LOW": "min",
        "SPOT_CLOSE": "last",

        "SPOT_VOLUME": "sum",

        "FUTURES_OPEN": "first",
        "FUTURES_HIGH": "max",
        "FUTURES_LOW": "min",
        "FUTURES_CLOSE": "last",
        "FUTURES_OI": "last",
        "FUTURES_VOLUME": "sum",
        "FUTURES_LOT_SIZE": "last",
        "FUTURES_EXPIRY": "last",

        "OPTION_OPEN": "first",
        "OPTION_HIGH": "max",
        "OPTION_LOW": "min",
        "OPTION_CLOSE": "last",
        "OPTION_OI": "last",
        "OPTION_INTRINSIC_VALUE": "last",
        "OPTION_EXPIRY": "last",
        "OPTION_LOT_SIZE": "last",
    }

    # Group by
    result = (
        df.groupby(
            [
                "SYMBOL",
                "OPTION_STRIKE",
                "OPTION_TYPE",
                "BUCKET"
            ]
        )
        .agg(ohlc)
        .reset_index()
    )

    # Date + time columns
    result["DATE"] = result["BUCKET"].dt.date
    result["TIME"] = result["BUCKET"].dt.time
    result = result.drop(columns=["BUCKET"])

    # Sorting for sequential candles
    result = result.sort_values(
        by=["DATE", "TIME", "OPTION_STRIKE", "OPTION_TYPE"]
    )

    # ⭐ Keep only the user-requested columns in exact order
    required_cols = [
        "SYMBOL",
        "DATE",
        "TIME",
        "SPOT_OPEN",
        "SPOT_HIGH",
        "SPOT_LOW",
        "SPOT_CLOSE",
        "SPOT_VOLUME",
        "FUTURES_EXPIRY",
        "FUTURES_OPEN",
        "FUTURES_HIGH",
        "FUTURES_LOW",
        "FUTURES_CLOSE",
        "FUTURES_OI",
        "FUTURES_VOLUME",
        "FUTURES_LOT_SIZE",
        "OPTION_EXPIRY",
        "OPTION_STRIKE",
        "OPTION_TYPE",
        "OPTION_LOT_SIZE",
        "OPTION_OI",
        "OPTION_INTRINSIC_VALUE",
        "OPTION_OPEN",
        "OPTION_HIGH",
        "OPTION_LOW",
        "OPTION_CLOSE"
    ]

    result = result[required_cols]

    # Save to CSV
    output_file = input_file.replace(".csv", f"_{tf_minutes}min.csv")
    result.to_csv(output_file, index=False)

    print(f"✔ Created → {output_file}")


# Example usage
create_multi_tf("NIFTY_MONTHLY_OPTIONS_FUTURES_MINUTE_DATA.csv", tf_minutes=5)
create_multi_tf("NIFTY_MONTHLY_OPTIONS_FUTURES_MINUTE_DATA.csv", tf_minutes=10)
create_multi_tf("NIFTY_MONTHLY_OPTIONS_FUTURES_MINUTE_DATA.csv", tf_minutes=15)
create_multi_tf("NIFTY_MONTHLY_OPTIONS_FUTURES_MINUTE_DATA.csv", tf_minutes=30)
create_multi_tf("NIFTY_MONTHLY_OPTIONS_FUTURES_MINUTE_DATA.csv", tf_minutes=60)

