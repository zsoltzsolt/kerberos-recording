import subprocess
import requests
import re
import yaml
import os
import csv

def load_config(config_path="agent_config.yaml"):
    with open(config_path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)


def get_agents():
    result = subprocess.run(
        ["docker", "ps", "--format", "{{.Names}}\t{{.Ports}}"],
        capture_output=True,
        text=True,
        check=True
    )

    agents = []

    for line in result.stdout.strip().splitlines():
        if not line.strip():
            continue

        container_name, ports = line.split("\t", 1)

        if not container_name.startswith("kerberos-"):
            continue
        if container_name == "kerberos-vault":
            continue

        match = re.search(r"0\.0\.0\.0:(\d+)->80/tcp", ports)
        if not match:
            continue

        port = match.group(1)
        agent_name = container_name.replace("kerberos-", "", 1)

        agents.append({
            "name": agent_name,
            "url": f"http://localhost:{port}"
        })

    return agents

def update_dict(d, u):
    for k, v in u.items():
        if isinstance(v, dict):
            d[k] = update_dict(d.get(k, {}), v)
        else:
            d[k] = v
    return d

def configure_agent(agent, config):
    try:
        resp = requests.get(f"{agent['url']}/api/config", timeout=10)
        resp.raise_for_status()
        cfg = resp.json()["config"]

        ipcamera = cfg.get("capture", {}).get("ipcamera", {})
        width = ipcamera.get("width", 0)
        height = ipcamera.get("height", 0)

        if not width or not height:
            return

        motion_threshold = config.get("motion_threshold")

        if motion_threshold is not None:
             cfg["capture"]["pixelChangeThreshold"] = int(width * height * motion_threshold)

        for key in ["prerecording", "postrecording", "maxlengthrecording", "fragmented", "fragmentedduration", "continuous"]:
            if key in config:
                cfg["capture"][key] = config[key]

        cfg["region"] = {
            "name": config.get("region_name", "full_frame"),
            "rectangle": {
                "x1": 0,
                "y1": 0,
                "x2": int(width),
                "y2": int(height)
            },
            "polygon": [
                {
                    "id": "test",
                    "coordinates": [
                        {"x": 0, "y": 0},
                        {"x": int(width), "y": 0},
                        {"x": int(width), "y": int(height)},
                        {"x": 0, "y": int(height)}
                    ]
                }
            ]
        }

        try:
            post_resp = requests.post(
                f"{agent['url']}/api/config",
                json=cfg,
                headers={"Content-Type": "application/json"},
                timeout=10
            )
            post_resp.raise_for_status()
            print(f"ROI updated for {agent['name']} to {width}x{height}")
            return 1
        except requests.exceptions.ReadTimeout:
            print(f"ROI updated for {agent['name']} to {width}x{height} (agent restarted)")
            return 0

    except Exception as e:
        return 0


def main():
    config = load_config()
    agents = get_agents()
    print(f"Found {len(agents)} Kerberos agents")
    count = 0

    for agent in agents:
        print(f"Configuring {agent['name']}...")
        val = configure_agent(agent, config)
        count += val if val else 0

    print(f"Configured {count} agents")


if __name__ == "__main__":
    main()