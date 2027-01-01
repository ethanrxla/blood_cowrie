apt update
apt install nginx postgresql gunicorn
systemctl enable --now orders
nginx -t
systemctl reload nginx
crontab -e
tail /var/log/archive.log
