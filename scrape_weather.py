# %%writefile scrape_weather.py
import os
import sqlite3
import requests
import xml.etree.ElementTree as ET
import pandas as pd

# Configure Database Path
db_path = 'weather_data.db'
url = 'https://ims.gov.il/sites/default/files/ims_data/xml_files/imslasthour.xml'

# Meteorological parameter mapping
metrics_map = {
    'TD': 'Temperature (°C)',
    'TDmax': 'Max Temperature (°C)',
    'TDmin': 'Min Temperature (°C)',
    'TG': 'Ground Temperature (°C)',
    'RH': 'Relative Humidity (%)',
    'Rain': 'Rainfall (mm)',
    'WS': 'Wind Speed (m/s)',
    'WSmax': 'Max Wind Speed (m/s)',
    'WD': 'Wind Direction (°)',
    'BP': 'Barometric Pressure (hPa)',
    'Grad': 'Global Radiation (W/m²)',
    'DiffR': 'Diffuse Radiation (W/m²)',
    'NIP': 'Direct Radiation (W/m²)'
}

try:
    response = requests.get(url, timeout=30)
    response.raise_for_status()
    xml_data = response.content

    root = ET.fromstring(xml_data)
    observations = root.findall('.//Observation')

    stations_list = []
    for obs in observations:
        station_dict = {}
        station_dict['Station Name'] = obs.findtext('stn_name')
        station_dict['Station Number'] = obs.findtext('stn_num')
        station_dict['Observation Time'] = obs.findtext('time_obs')

        for child in obs:
            tag = child.tag
            val = child.text
            if val is not None:
                val = val.strip()
                if tag in metrics_map:
                    station_dict[metrics_map[tag]] = val
                elif tag not in ['stn_name', 'stn_num', 'time_obs']:
                    station_dict[tag] = val

        if station_dict.get('Station Name'):
            stations_list.append(station_dict)

    if stations_list:
        df_new = pd.DataFrame(stations_list)

        # De-duplicate
        if 'Observation Time' in df_new.columns:
            df_new.sort_values(by='Observation Time', ascending=False, inplace=True)
        df_new.drop_duplicates(subset=['Station Name'], keep='first', inplace=True)

        # Connect and append data
        conn = sqlite3.connect(db_path)

        # Automatically initialize the table schema if it doesn't exist yet
        df_new.head(0).to_sql('ims_hourly_weather', conn, if_exists='append', index=False)

        # Create unique constraint to prevent duplicate entries
        conn.execute('CREATE UNIQUE INDEX IF NOT EXISTS idx_station_time ON ims_hourly_weather ("Station Name", "Observation Time")')

        added_count = 0
        for _, row in df_new.iterrows():
            try:
                row.to_frame().T.to_sql('ims_hourly_weather', conn, if_exists='append', index=False)
                added_count += 1
            except sqlite3.IntegrityError:
                pass

        conn.close()
        print(f"Successfully parsed and added {added_count} new entries to database.")
    else:
        print("No records found.")

except Exception as e:
    print(f"Error processing IMS feed: {e}")
