"""Supervise Postfix and its private lookup service; never configure outbound relay."""
import os,re,signal,subprocess,sys,time
from pathlib import Path
DOMAIN=os.environ.get('REPORTING_DOMAIN','')
if not re.fullmatch(r'[a-z0-9](?:[a-z0-9.-]{0,251}[a-z0-9])?',DOMAIN) or '.' not in DOMAIN:
    raise SystemExit('A reporting hostname is required')
state=Path('/state');state.mkdir(exist_ok=True,mode=0o700)
if (state.stat().st_uid,state.stat().st_gid)!=(1001,1001):os.chown(state,1001,1001)
if state.stat().st_mode&0o7777!=0o2770:os.chmod(state,0o2770)
Path('/run/edcom').mkdir(parents=True,exist_ok=True)
settings={
 'alias_maps':'','alias_database':'','myhostname':DOMAIN,'mydomain':DOMAIN,'myorigin':DOMAIN,'mydestination':'',
 'inet_interfaces':'all','inet_protocols':'ipv4','mynetworks':'127.0.0.0/8',
 'relay_domains':DOMAIN,'relay_recipient_maps':'socketmap:unix:/run/edcom/recipients:aliases',
 'smtpd_relay_restrictions':'reject_unauth_destination',
 'smtpd_recipient_restrictions':'reject_non_fqdn_recipient, reject_unlisted_recipient',
 'smtpd_reject_unlisted_recipient':'yes','smtpd_sasl_auth_enable':'no',
 'smtpd_proxy_filter':'127.0.0.1:10025','smtpd_proxy_timeout':'30s',
 # The private SMTP sink does not implement DSN or SMTPUTF8. Do not
 # advertise extensions whose MAIL/RCPT parameters it cannot accept.
 'smtpd_discard_ehlo_keywords':'dsn','smtputf8_enable':'no',
 'smtpd_proxy_options':'','smtpd_recipient_limit':'1','relay_transport':'blocked:4.3.0 Queued delivery is disabled','default_transport':'error:Outbound delivery disabled',
 'local_transport':'error:Local delivery disabled','virtual_transport':'error:Virtual delivery disabled',
 'message_size_limit':str(12*1024*1024),'mailbox_size_limit':'0',
 'smtpd_timeout':'60s','smtpd_client_connection_count_limit':'5',
 'smtpd_client_connection_rate_limit':'60','smtpd_client_message_rate_limit':'120',
 'smtpd_tls_security_level':'may','smtpd_tls_cert_file':'/certs/fullchain.pem',
 'smtpd_tls_key_file':'/certs/privkey.pem','smtpd_tls_protocols':'>=TLSv1.2',
 'smtpd_tls_mandatory_protocols':'>=TLSv1.2','smtpd_tls_loglevel':'0',
 'maillog_file':'/dev/stdout','compatibility_level':'3.6',
 'maximal_queue_lifetime':'7d',
 'bounce_queue_lifetime':'0','notify_classes':'','delay_warning_time':'0',
 'smtpd_banner':'$myhostname ESMTP reporting receiver',
}
for name,value in settings.items():subprocess.run(['postconf','-e',name+'='+value],check=True)
subprocess.run(['postconf','-M','smtp/inet=smtp inet n - n - 10 smtpd'],check=True)
subprocess.run(['postconf','-M','blocked/unix=blocked unix - - n - - error'],check=True)
subprocess.run(['postfix','check'],check=True)
children=[subprocess.Popen([sys.executable,'/receiver/receiver.py','lookup']),subprocess.Popen([sys.executable,'/receiver/receiver.py','smtp'])]
for _ in range(50):
    if Path('/run/edcom/recipients').exists():break
    if children[0].poll() is not None:raise SystemExit('Lookup service failed')
    time.sleep(.1)
import socket
for _ in range(50):
    try:
        with socket.create_connection(('127.0.0.1',10025),timeout=.2):break
    except OSError:time.sleep(.1)
else:raise SystemExit('Private reception did not become ready')
children.append(subprocess.Popen(['postfix','start-fg']))
def stop(signum,frame):
    for child in children:
        if child.poll() is None:child.terminate()
signal.signal(signal.SIGTERM,stop);signal.signal(signal.SIGINT,stop)
while all(child.poll() is None for child in children):time.sleep(.2)
stop(None,None)
for child in children:
    try:child.wait(timeout=15)
    except subprocess.TimeoutExpired:child.kill();child.wait()
raise SystemExit(1)
