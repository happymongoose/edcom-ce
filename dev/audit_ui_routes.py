"""Source-only route inventory. Run inside Docker; never reads account data."""
import argparse
import re
from pathlib import Path

GROUPS = {
    'overview': ('',),
    'workspace': ('workspace',),
    'images': ('images',),
    'authentication': ('login','activate','reset','emailreset','welcome'),
    'administration': ('frontends','gallerytemplates','formtemplates','beefreetemplates','signupsettings','customers'),
    'delivery settings': ('policies','domaingroups','servers','dkim','warmups','mailgun','ses','sparkpost','easylink','smtprelays','routes'),
    'operational reporting': ('emaildelivery','ipreputation','ipdelivery','adminlog','backups','dmarc-reporting','deliverability','custbcs','custbcsbybc','statmsgs'),
    'account settings': ('settings','user','changepass','openticket','customdomains','domainthrottles'),
    'people': ('contacts','segments','suppression','exclusion','exports'),
    'emails': ('broadcasts','transactional'),
    'automations': ('funnels','automations'),
    'diagnostics': ('automation-processing-status','automation-segment-trigger-status','automation-trigger-events','debug-email-logs'),
    'integrations': ('connect','webhooks','zapier','pabbly'),
    'public journey configuration': ('forms',),
}


def inventory(root):
    source=(root/'client/src/Routes.js').read_text()
    routes=re.findall(r'<AppliedRoute\s+path="([^"]+)"\s+exact\s+component=\{([^}]+)\}',source)
    result=[]
    for route,component in routes:
        prefix=route.split('/')[1]
        group=next((name for name,prefixes in GROUPS.items() if prefix in prefixes),None)
        result.append({'route':route,'component':component,'group':group})
    if not result:raise ValueError('No application routes found')
    if len({row['route'] for row in result})!=len(result):raise ValueError('Duplicate route patterns')
    return result


def report(rows):
    lines=['# EDCOM UI route inventory','',
           'Generated from local route declarations. This maps source coverage; it does not certify browser behaviour.',
           '',f'{len(rows)} exact route patterns. Existing identifiers and paths are retained.',
           '', '| Route | Component | Workstream | Acceptance |','| --- | --- | --- | --- |']
    for row in rows:
        lines.append('| `'+row['route']+'` | `'+row['component']+'` | '+(row['group'] or 'UNMAPPED')+' | Journey check pending |')
    return '\n'.join(lines)+'\n'


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--root',type=Path,default=Path('/workspace'));args=parser.parse_args()
    rows=inventory(args.root)
    print(report(rows),end='')
    if any(row['group'] is None for row in rows):raise SystemExit(1)
