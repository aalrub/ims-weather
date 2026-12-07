import sqlite3
import xml.etree.ElementTree as ET
import pandas as pd
import requests

# Configure Database Path and Source Feed
DB_PATH = "weather_data.db"
TABLE_NAME = "ims_hourly_weather"
URL = "https://ims.gov.il/sites/default/files/ims_data/xml_files/imslasthour.xml"

# Meteorological parameter mapping
METRICS_MAP = {
    "TD": "Temperature (°C)",
    "TDmax": "Max Temperature (°C)",
    "TDmin": "Min Temperature (°C)",
    "TG": "Ground Temperature (°C)",
    "RH": "Relative Humidity (%)",
    "Rain": "Rainfall (mm)",
    "WS": "Wind Speed (m/s)",
    "WSmax": "Max Wind Speed (m/s)",
    "WD": "Wind Direction (°)",
    "BP": "Barometric Pressure (hPa)",
    "Grad": "Global Radiation (W/m²)",
    "DiffR": "Diffuse Radiation (W/m²)",
    "NIP": "Direct Radiation (W/m²)",
}


def fetch_and_parse_xml(url: str) -> pd.DataFrame:
    headers = {
        "User-Agent": "Mozilla/5.0 (compatible; IMSWeatherCrawler/1.0)"
    }
    response = requests.get(url, headers=headers, timeout=30)
    response.raise_for_status()

    root = ET.fromstring(response.content)
    observations = root.findall(".//Observation")

    stations_list = []
    for obs in observations:
        station_dict = {
            "Station Name": (obs.findtext("stn_name") or "").strip() or None,
            "Station Number": (obs.findtext("stn_num") or "").strip() or None,
            "Observation Time": (obs.findtext("time_obs") or "").strip() or None,
        }

        for child in obs:
            tag = child.tag
            if tag in ("stn_name", "stn_num", "time_obs"):
                continue
            if child.text is not None:
                val = child.text.strip()
                if val != "":
                    col_name = METRICS_MAP.get(tag, tag)
                    station_dict[col_name] = val

        if station_dict["Station Name"] and station_dict["Observation Time"]:
            stations_list.append(station_dict)

    if not stations_list:
        raise ValueError("No valid <Observation> records found in IMS XML feed.")

    df = pd.DataFrame(stations_list)
    df.sort_values(by="Observation Time", ascending=False, inplace=True)
    df.drop_duplicates(subset=["Station Name"], keep="first", inplace=True)
    return df


def save_to_sqlite(df: pd.DataFrame, db_path: str, table_name: str) -> int:
    conn = sqlite3.connect(db_path)
    try:
        # Ensure table exists with all current columns
        df.head(0).to_sql(table_name, conn, if_exists="append", index=False)

        # Add any newly discovered XML columns dynamically if schema evolves
        existing_cols = {
            row[1] for row in conn.execute(f'PRAGMA table_info("{table_name}")').fetchall()
        }
        for col in df.columns:
            if col not in existing_cols:
                conn.execute(f'ALTER TABLE "{table_name}" ADD COLUMN "{col}" TEXT')

        conn.execute(
            f'CREATE UNIQUE INDEX IF NOT EXISTS idx_station_time '
            f'ON "{table_name}" ("Station Name", "Observation Time")'
        )

        columns = list(df.columns)
        col_sql = ", ".join(f'"{c}"' for c in columns)
        placeholders = ", ".join("?" for _ in columns)
        insert_sql = f'INSERT OR IGNORE INTO "{table_name}" ({col_sql}) VALUES ({placeholders})'

        before_changes = conn.total_changes
        rows = [
            tuple(None if pd.isna(val) else str(val) for val in record)
            for record in df.itertuples(index=False, name=None)
        ]
        conn.executemany(insert_sql, rows)
        conn.commit()
        return conn.total_changes - before_changes
    finally:
        conn.close()


def main() -> None:
    try:
        df_new = fetch_and_parse_xml(URL)
        added_count = save_to_sqlite(df_new, DB_PATH, TABLE_NAME)
        print(
            f"Fetched {len(df_new)} station observations; "
            f"added {added_count} new rows to {DB_PATH}."
        )
    except Exception as exc:
        print(f"Error processing IMS feed: {exc}")
        raise


if __name__ == "__main__":
    main()