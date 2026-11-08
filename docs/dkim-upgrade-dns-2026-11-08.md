# Prepared Beacon signing-key DNS additions — 8 November 2026

These are additional TXT records in the beaconschoolsupport.co.uk DNS zone. Keep the existing dkim selector records and SPF, DMARC and MX settings. The new private keys stay on the EDCOM server; this document contains public records only.

## beaconschoolsupport.co.uk

Type: TXT

Host within the beaconschoolsupport.co.uk zone: edcom20261108._domainkey

Full record name: edcom20261108._domainkey.beaconschoolsupport.co.uk

Value:

v=DKIM1; k=rsa; p=MIIBIjANBgkqhkiG9w0BAQEFAAOCAQ8AMIIBCgKCAQEAwaKAIXhRlzCNG7UOkxjDD9+LMTqPyLdGGdWKyDqWPdA3D1ZEAY+oir3kD24ucz2fsvExKyXp61qYV2aKriDdIxSXPF6TOkWbS8nizIGWBjaOkB//pfyJv+CTQ8qQr/J7ZoXlnSfSgoE5ihgke5oVmFMm9HRoGr4yS7D+SUFf6E2C24ulB5p+PPhlqtRsuUSsfauAu3JNLYtoO5OwN4VSu72qKj/SmqpQ8UyCxouNDXB4YRnsTpIEEQLPIPD/2dh+hGx2FCZRuzloMm4d4lgiP7A0jQTMtOzXmR/pmcsWco6EBLlKryMsPuCkNFWuXF5Iy4Lsdc5MdkbNxE/5gMTydQIDAQAB

## mta.beaconschoolsupport.co.uk

Type: TXT

Host within the beaconschoolsupport.co.uk zone: edcom20261108._domainkey.mta

Full record name: edcom20261108._domainkey.mta.beaconschoolsupport.co.uk

Value:

v=DKIM1; k=rsa; p=MIIBIjANBgkqhkiG9w0BAQEFAAOCAQ8AMIIBCgKCAQEAwUbuww5kUj3+NiJDVfRqQOVYA8LzDaxYYWV1OAJJBdP5sy9nOMyR09a8mjqVj4TZ8DkkmmPE4ba0VS1JYU4uQtGN/mLfyV/d0osbsrZ1yhe83mgiabZcrWnD8n3LwjlLWCN7SVnEcT3PJWy7CHx5/lPPl/rkoiag/fRbic0IdKjo3fe68/mSsSFkCCzsEE3GLRo39oqN/oOHe/tjDM3+AdNOY1tST9KmdSXEAU9AmYHN+o5Wn1eCv4hXzHaZu5gxbuKnar/0EFas1ICEA3+Xcnd2Ifp3ji9R/P7DReT+mMvGnRhZj5nZThDHHR5VpHHo3KBaSMJaCvqXBLAbob7pmQIDAQAB

EDCOM checks these prepared records automatically and flags changed signing settings. Publishing them does not switch active signing. Once both records are visible, the final changeover needs a verified rollout and received-email check; retain the old records during overlap.
