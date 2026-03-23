set -e

cd /home/ubuntu/kerberos/recording
python3 fetch_camera_urls.py
docker ps -a --format '{{.Names}}' | grep -E '^kerberos-cam' | xargs -r docker rm -f
sudo python3 generate_compose.py
docker compose -f docker-compose.yaml up -d --remove-orphans
sudo python3 configure_agents.py

