import csv
import yaml
import os
import json
import sys

if os.geteuid() != 0:
    print("ERROR: This script must be run with sudo/root privileges.")
    print("Example: sudo python3 generate_compose.py")
    sys.exit(1)

CSV_FILE = 'cameras.csv'
OUTPUT_FILE = 'docker-compose.yaml'

def generate_compose():
    compose_data = {
        'services': {
            'mongo': {
                'image': 'mongo:4.4.16',
                'container_name': 'mongo',
                'hostname': 'mongo',
                'restart': 'unless-stopped',
                'volumes': ['./mongodb:/data/db'],
                'environment': {
                    'MONGO_INITDB_ROOT_USERNAME': 'root',
                    'MONGO_INITDB_ROOT_PASSWORD': 'pass'
                },
                'healthcheck': {
                    'test': ["CMD-SHELL", "echo 'db.runCommand(\"ping\").ok' | mongo mongodb://root:pass@localhost:27017/admin --quiet"],
                    'interval': '10s',
                    'timeout': '10s',
                    'retries': 5,
                    'start_period': '40s'
                }
            },
            'rabbitmq': {
                'image': 'rabbitmq:3-management',
                'container_name': 'rabbitmq',
                'hostname': 'rabbitmq',
                'restart': 'unless-stopped',
                'ports': [
                    '5672:5672',    # AMQP
                    '15672:15672',  # Management UI
                    '1883:1883'     # MQTT
                ],
                'environment': {
                    'RABBITMQ_DEFAULT_USER': 'guest',
                    'RABBITMQ_DEFAULT_PASS': 'guest'
                },
                'command': (
                    'bash -c "rabbitmq-plugins enable --offline rabbitmq_mqtt rabbitmq_management '
                    '&& rabbitmq-server"'
                ),
                'healthcheck': {
                    'test': ['CMD', 'rabbitmq-diagnostics', '-q', 'ping'],
                    'interval': '10s',
                    'timeout': '10s',
                    'retries': 10,
                    'start_period': '20s'
                }
            },
            'vault': {
                'image': 'uugai/vault:v1.0.6',
                'container_name': 'kerberos-vault',
                'hostname': 'kerberos-vault',
                'restart': 'unless-stopped',
                'depends_on': {
                    'mongo': {'condition': 'service_healthy'}
                },
                'ports': ['8090:80'],
                'volumes': ['./vault:/vault'],
                'environment': {
                    'GIN_MODE': 'release',
                    'KERBEROS_LOGIN_USERNAME': 'root',
                    'KERBEROS_LOGIN_PASSWORD': 'pass',
                    'MONGODB_DATABASE_STORAGE': 'KerberosStorage',
                    'MONGODB_HOST': 'mongo',
                    'MONGODB_DATABASE_CREDENTIALS': 'admin',
                    'MONGODB_USERNAME': 'root',
                    'MONGODB_PASSWORD': 'pass',
                    'MQTTURI': '',
                    'MQTT_USERNAME': '',
                    'MQTT_PASSWORD': '',
                    'CONTINUOUS_FORWARDING': 'false'
                }
            },
            'minio': {
                'image': 'quay.io/minio/minio',
                'container_name': 'minio',
                'hostname': 'minio',
                'restart': 'unless-stopped',
                'command': 'server /data --console-address ":9090"',
                'ports': ['9000:9000', '9090:9090'],
                'volumes': ['./minio:/data'],
                'environment': {
                    'MINIO_ROOT_USER': 'ROOTNAME',
                    'MINIO_ROOT_PASSWORD': 'CHANGEME123',
                    'MINIO_PROMETHEUS_AUTH_TYPE': 'public'
                }
            }
        }
    }

    port_start = 7800
    camera_count = 0

    with open(CSV_FILE, mode='r', encoding='utf-8') as f:
        reader = csv.DictReader(f)
        for row in reader:
            working = row.get('working', '').strip()
            if working == 'False':
                continue
            name = row.get('name', '').strip()
            import re
            clean_name = re.sub(r'[^a-zA-Z0-9_]', '', name.replace(' ', '_')).lower()
            rtsp_url = row.get('rtsp_url', '').strip()

            if rtsp_url == 'N/A' or not rtsp_url:
                continue

            service_name = f"cam_{clean_name}"
            if service_name in compose_data['services']:
                service_name = f"{service_name}_{camera_count}"

            compose_data['services'][service_name] = {
                'image': 'diriczizsolt/kerberos-agent:latest',
                'container_name': f'kerberos-{service_name}',
                'restart': 'unless-stopped',
                'ports': [f'{port_start}:80'],
                'environment': {
                    'TZ': 'Europe/Bucharest',
                    'AGENT_NAME': name,
                    'AGENT_CAPTURE_IPCAMERA_RTSP': rtsp_url
                },
                'volumes': [
                    f'/srv/kerberos/{service_name}/config:/home/agent/data/config',
                    f'/srv/kerberos/{service_name}/recordings:/home/agent/data/recordings'
                ]
            }
            

            config_dir = f'/srv/kerberos/{service_name}/config'
            recordings_dir = f'/srv/kerberos/{service_name}/recordings'
            
            os.makedirs(config_dir, exist_ok=True)
            os.makedirs(recordings_dir, exist_ok=True)
            
            try:
                os.chown(config_dir, 100, 101)
                os.chown(recordings_dir, 100, 101)
            except Exception as e:
                pass
            
            try:
                with open('default_config.json', 'r') as cf:
                    cfg = json.load(cf)
                    
                cfg["name"] = service_name
                if "capture" not in cfg:
                    cfg["capture"] = {}
                cfg["capture"]["name"] = service_name
                cfg["cloud"] = "kstorage"
                cfg["kstorage"] = {
                    "uri": "http://kerberos-vault:80/api",
                    "access_key": "4QqI9V6oNurSYrPZ",
                    "secret_access_key": "kJFpT3mXw#0P5ys5Lz3lT49VPX",
                    "provider": "aws-s3",
                    "directory": service_name,
                    "max_retries": "3",
                    "timeout": "30"
                }

                if "ipcamera" not in cfg["capture"]:
                    cfg["capture"]["ipcamera"] = {}
                cfg["capture"]["ipcamera"]["rtsp"] = rtsp_url
                cfg["capture"]["ipcamera"]["sps_nalus"] = []
                cfg["capture"]["ipcamera"]["pps_nalus"] = []
                cfg["capture"]["ipcamera"]["vps_nalus"] = []
                cfg["capture"]["ipcamera"]["width"] = 0
                cfg["capture"]["ipcamera"]["height"] = 0

                cfg["capture"]["pixelChangeThreshold"] = 150
                cfg["capture"]["prerecording"] = 5
                cfg["capture"]["postrecording"] = 10
                cfg["capture"]["maxlengthrecording"] = 300
                cfg["capture"]["continuous"] = "false"
                cfg["capture"]["motion"] = "true"
                cfg["capture"]["fragmented"] = "true"
                cfg["capture"]["fragmentedduration"] = 8
                
                with open(os.path.join(config_dir, 'config.json'), 'w') as cf:
                    json.dump(cfg, cf, indent=4)
                    
            except Exception as e:
                print(f"Failed to write config for {service_name}: {e}")

            port_start += 1
            camera_count += 1

    with open(OUTPUT_FILE, 'w', encoding='utf-8') as f:
        yaml.safe_dump(compose_data, f, default_flow_style=False, sort_keys=False)

    print(f"Generated {OUTPUT_FILE} with core services and {camera_count} cameras.")
    print(f"To use it: docker compose -f {OUTPUT_FILE} up -d")

if __name__ == "__main__":
    generate_compose()
