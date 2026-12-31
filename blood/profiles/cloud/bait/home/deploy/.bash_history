cd /srv/orders
git pull --ff-only
sudo systemctl restart orders
journalctl -u orders -n 30
