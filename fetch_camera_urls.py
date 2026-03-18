import csv
import json
import requests
import sys
from dotenv import load_dotenv
import os

load_dotenv()

API_URL = os.getenv("API_URL")
TOKEN = os.getenv("FUSUS_TOKEN")

def main():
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
    csv_path = "cameras.csv"

    print(f"\n{'Camera':<30} {'Working':<10} {'RTSP URL'}")
    print("-" * 120)

    working_count = 0
    with open(csv_path, "w", newline="") as csvfile:
        writer = csv.writer(csvfile)
        writer.writerow(["name", "rtsp_url", "working"])
        for cam in cameras:
            print(cam)
            print("\n\n")
            name = cam.get("name", "Unknown")
            rtsp = (
                (cam.get("liveVideoUrls") or {})
                .get("main") or {}
            ).get("cloud") or {}
            rtsp = rtsp.get("rtsp") or "N/A"

            working = bool(rtsp and rtsp != "N/A")
            status = "Yes" if working else "No"
            if working:
                working_count += 1

            display_rtsp = rtsp if len(rtsp) <= 60 else rtsp[:57] + "..."
            print(f"{name:<30} {status:<10} {display_rtsp}")
            writer.writerow([name, rtsp, working])
            
    return 0

if __name__ == "__main__":
    sys.exit(main())