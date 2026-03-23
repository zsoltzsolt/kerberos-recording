import csv
import os
import requests
import sys

API_URL = ""
TOKEN = ""

def main():
    if not API_URL or not TOKEN:
        print("ERROR: Missing API_URL or FUSUS_TOKEN environment variables", file=sys.stderr)
        return 1

    headers = {
        "Accept": "application/json",
        "Authorization": f"Token {TOKEN}"
    }

    print(f"Sending request to {API_URL}...", file=sys.stderr)

    try:
        resp = requests.get(API_URL, headers=headers, timeout=25)
        resp.raise_for_status()
        data = resp.json()
    except Exception as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 1

    cameras = data if isinstance(data, list) else data.get("results", [])
    csv_path = "cameras_3.csv"

    print(f"\n{'Camera':<30} {'Working':<10} {'RTSP URL'}")
    print("-" * 120)

    working_count = 0
    with open(csv_path, "w", newline="") as csvfile:
        writer = csv.writer(csvfile)
        writer.writerow(["name", "lon", "lat", "resolution"])

        for idx, cam in enumerate(cameras):
            name = cam.get("name", "Unknown")
            (lon, lat) = (cam.get("lon"), cam.get("lat"))
            resulution = cam.get("reportMeta").get("streamInformation").get("metrics").get("live").get("resolution")
            name = cam.get("name") + "_" + str(idx)
            
            writer.writerow([name, lon, lat, resulution])

    return 0

if __name__ == "__main__":
    sys.exit(main())