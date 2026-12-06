import os
import json
from selenium_backend.driver import get_edge_version, get_local_driver_version, download_edge_driver

def main():
    with open("config.json", "r") as f:
        config = json.load(f)
    
    driver_path = config.get("driver_path", "")
    if not driver_path or not os.path.exists(driver_path):
        print(f"Error: Driver not found at {driver_path}")
        return
    
    edge_version = get_edge_version(config.get("binary_path"))
    driver_version = get_local_driver_version(driver_path)
    
    print(f"Edge version: {edge_version}")
    print(f"Driver version: {driver_version}")
    
    if edge_version == driver_version:
        print("Versions match. Replacing with old version to test auto-download...")
        result = download_edge_driver("130.0.2849.56", driver_path)
        if result:
            new_version = get_local_driver_version(driver_path)
            print(f"Replaced driver with version {new_version}.")
            print("Run 'python main.py' to test auto-download.")
        else:
            print("Failed to download old driver.")
    else:
        print(f"Versions already mismatched ({edge_version} vs {driver_version}).")
        print("Run 'python main.py' to test auto-download.")

if __name__ == "__main__":
    main()
