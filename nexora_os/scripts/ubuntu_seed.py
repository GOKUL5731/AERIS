"""Build a private NoCloud CD from the diagnostic agent. No embedded credentials."""
from io import BytesIO
from pathlib import Path
import sys
import uuid
import pycdlib
import yaml

SERVICE = """[Unit]
Description=Aeris local network health
After=systemd-networkd.service systemd-resolved.service
StartLimitIntervalSec=0
[Service]
ExecStart=/usr/bin/python3 -I /usr/local/lib/aeris-health.py
Restart=always
RestartSec=15
NoNewPrivileges=yes
PrivateTmp=yes
ProtectSystem=strict
ProtectHome=yes
ProtectKernelTunables=yes
ProtectKernelModules=yes
ProtectControlGroups=yes
RestrictAddressFamilies=AF_UNIX AF_NETLINK AF_INET AF_INET6
[Install]
WantedBy=multi-user.target
"""


def build(path,mac):
    instance="aeris-"+uuid.uuid4().hex
    files={"meta-data":yaml.safe_dump({"instance-id":instance,"local-hostname":"aeris-ubuntu"}),
           "network-config":yaml.safe_dump({"version":2,"ethernets":{"aeris0":{
               "match":{"macaddress":mac},"set-name":"aeris0","dhcp4":True,"optional":True}}}),
           "user-data":"#cloud-config\n"+yaml.safe_dump({
               "users":[],"disable_root":True,"ssh_pwauth":False,"package_update":False,
               "write_files":[
                   {"path":"/usr/local/lib/aeris-health.py","permissions":"0644",
                    "content":Path(__file__).with_name("ubuntu_health.py").read_text(encoding="utf8")},
                   {"path":"/etc/systemd/system/aeris-health.service","permissions":"0644","content":SERVICE}],
               "runcmd":[["systemctl","mask","--now","ssh.socket","ssh.service"],
                         ["systemctl","daemon-reload"],["systemctl","enable","--now","aeris-health.service"]]})}
    iso=pycdlib.PyCdlib()
    iso.new(vol_ident="CIDATA",rock_ridge="1.09",joliet=3)
    for index,(name,text) in enumerate(files.items()):
        raw=text.encode()
        iso.add_fp(BytesIO(raw),len(raw),iso_path=f"/DATA{index}.TXT;1",rr_name=name,joliet_path="/"+name)
    iso.write(str(path))
    iso.close()


if __name__=="__main__":
    build(Path(sys.argv[1]),sys.argv[2])
