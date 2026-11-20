import re

path = "/etc/nginx/nginx.conf"
with open(path, "r") as f:
    content = f.read()

target = '185-149-147-251.nip.io 127.0.0.1:9443;'
replacement = """185-149-147-251.nip.io 127.0.0.1:9443;
        aidaplatform.ru        127.0.0.1:9443;
        www.aidaplatform.ru    127.0.0.1:9443;
        aida-platform.ru       127.0.0.1:9443;
        www.aida-platform.ru   127.0.0.1:9443;"""

if "aidaplatform.ru" not in content:
    content = content.replace(target, replacement)
    with open(path, "w") as f:
        f.write(content)
    print("nginx.conf stream map updated!")
else:
    print("nginx.conf already has aidaplatform.ru")
