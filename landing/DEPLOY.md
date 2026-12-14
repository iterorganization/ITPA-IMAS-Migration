# Landing page: fresh install on the VM (cheat sheet)

Run on the server VM from the repository checkout. Details: [README.md](README.md).

## 0. Check prerequisites

```bash
systemctl is-active simdb-server simdb-dashboard   # both must say "active"
cd ~/ITPA-IMAS-Migration                           # repository checkout
```

## 1. Remove the old install

```bash
sudo make -C landing uninstall                      # stop, disable and remove the systemd unit
sudo rm -rf /opt/itpea-landing /etc/itpea-landing   # delete copied files, env file and TLS cert
```

## 2. Get the code

```bash
git fetch origin                                    # fetch latest branches
git checkout main && git pull                       # or the branch you want to deploy
```

## 3. Install

```bash
sudo make -C landing install                        # copy to /opt/itpea-landing, create env file, enable unit
```

## 4. Enable HTTPS (F5 forwards on 443)

```bash
sudo make -C landing tls-selfsigned                 # self-signed cert in /etc/itpea-landing/tls
echo 'COMPOSE_FILE=docker-compose.yml:docker-compose.https.yml' \
  | sudo tee -a /etc/itpea-landing/itpea-landing.env   # turn on the 443 listener
```

## 5. Start

```bash
sudo systemctl start itpea-landing                  # start the nginx container
sudo firewall-cmd --add-port=8081/tcp --add-port=443/tcp --permanent && sudo firewall-cmd --reload   # open ports (no-op if already open)
```

## 6. Verify

```bash
systemctl status itpea-landing --no-pager           # unit is active
sudo docker ps --filter name=itpea-landing          # container is up and healthy
curl -s  http://localhost:8081/healthz              # HTTP listener: prints "ok"
curl -sk https://localhost/healthz                  # HTTPS listener: prints "ok"
curl -sI http://localhost:8081/assets/images/favicon.png | head -1   # page assets are served (200)
```

Then open https://itpea-db.iter.org (Ctrl+Shift+R to bypass the browser cache).

## Later: update, logs, stop

```bash
git pull && sudo make -C landing update             # build the page, deploy it and reload
sudo docker logs --tail 50 itpea-landing            # nginx logs
sudo journalctl -u itpea-landing --no-pager -n 50   # service logs
sudo systemctl stop itpea-landing                   # stop the landing page
```
