"""Stage an extracted LOCAL review image on native Linux volumes; no server access."""
import json,os,shutil
from datetime import datetime,timedelta,timezone
from pathlib import Path
import sys
sys.path.insert(0,'/workspace/dev/release_tools')
from frontend_assets import inventory,merge_static
from cryptography import x509
from cryptography.x509.oid import NameOID
from cryptography.hazmat.primitives import hashes,serialization
from cryptography.hazmat.primitives.asymmetric import rsa
import ipaddress

candidate=Path('/candidate');previous=Path('/previous')
expected=inventory(candidate);older=inventory(previous)
for source,target in ((candidate,Path('/next-html')),(previous,Path('/previous-html'))):
    if any(source.rglob('*.pem')):raise SystemExit('Unexpected key material in frontend')
    files=list(source.rglob('*'))
    if any(path.is_symlink() for path in files):raise SystemExit('Frontend symlink rejected')
    for name in ('i','transfer'):
        if (source/name).exists() and any(path.is_file() for path in (source/name).rglob('*')):
            raise SystemExit('Customer data must not be packaged in a frontend image')
    shutil.copytree(source,target,dirs_exist_ok=True)
merge_static(previous,Path('/shared-static'))
old_hashes={path:sha for path,sha in older.items() if path.startswith('/static/')}
merge_static(candidate,Path('/shared-static'))
from frontend_assets import digest
assert all(digest(Path('/shared-static')/path.removeprefix('/static/'))==sha for path,sha in old_hashes.items())
for root in (Path('/next-html'),Path('/previous-html'),Path('/shared-static')):
    root.chmod(0o755)
    for path in root.rglob('*'):path.chmod(0o755 if path.is_dir() else 0o644)
certs=Path('/certs');certs.mkdir(exist_ok=True)
key=rsa.generate_private_key(public_exponent=65537,key_size=2048)
name=x509.Name([x509.NameAttribute(NameOID.COMMON_NAME,'EDCOM local UI acceptance only')])
now=datetime.now(timezone.utc)
cert=(x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key()).serial_number(x509.random_serial_number())
    .not_valid_before(now-timedelta(minutes=2)).not_valid_after(now+timedelta(days=2))
    .add_extension(x509.BasicConstraints(ca=True,path_length=0),critical=True)
    .add_extension(x509.SubjectAlternativeName([x509.DNSName('edcom-ui-candidate.fixture.invalid'),x509.DNSName('edcom-ui-previous.fixture.invalid'),x509.DNSName('localhost'),x509.IPAddress(ipaddress.ip_address('127.0.0.1'))]),critical=False)
    .sign(key,hashes.SHA256()))
public=cert.public_bytes(serialization.Encoding.PEM)
(certs/'certificate.pem').write_bytes(public)
(certs/'private.key').write_bytes(key.private_bytes(serialization.Encoding.PEM,serialization.PrivateFormat.PKCS8,serialization.NoEncryption()))
for path in (certs,certs/'private.key',certs/'certificate.pem'):
    os.chown(path,101,101);path.chmod(0o750 if path.is_dir() else 0o640)
Path('/results/edcom-ui-local-ca.pem').write_bytes(public)
source=Path('/workspace/config/nginx.ssl.server.conf').read_text()
source=source.replace('listen       443 ssl;','listen       8443 ssl;').replace('listen  [::]:443 ssl;','listen  [::]:8443 ssl;').replace('listen       80;','listen       8080;').replace('listen  [::]:80;','listen  [::]:8080;')
source=source.replace('/config/certificate_chain.crt','/certs/certificate.pem').replace('/config/private.key','/certs/private.key').replace('http://api:8000','http://edcom-api:8000')
conf='''worker_processes 1;
pid /tmp/nginx.pid;
error_log /dev/stderr notice;
events { worker_connections 256; }
http { include /etc/nginx/mime.types; default_type application/octet-stream; access_log off;
client_body_temp_path /tmp/client; proxy_temp_path /tmp/proxy; fastcgi_temp_path /tmp/fastcgi; uwsgi_temp_path /tmp/uwsgi; scgi_temp_path /tmp/scgi;
client_max_body_size 500m;
'''+source+'\n}\n'
fixture=Path('/fixture');fixture.mkdir(exist_ok=True);fixture.chmod(0o755)
(fixture/'nginx.conf').write_text(conf);(fixture/'nginx.conf').chmod(0o644)
http_source=Path('/workspace/config/nginx.server.conf').read_text().replace('listen       80;','listen       8080;').replace('listen  [::]:80;','listen  [::]:8080;').replace('http://api:8000','http://edcom-api:8000')
(fixture/'nginx-http.conf').write_text(conf.replace(source,http_source));(fixture/'nginx-http.conf').chmod(0o644)
Path('/results/edcom-ui-assets-stage.json').write_text(json.dumps({'candidate_inventory':expected,'previous_inventory':older,'previous_static_files_preserved':len(old_hashes),'native_linux_volumes':True,'private_key_in_git':False},indent=2))
print(json.dumps({'candidate_assets':len(expected),'previous_assets':len(older),'previous_static_files_preserved':len(old_hashes)}))
