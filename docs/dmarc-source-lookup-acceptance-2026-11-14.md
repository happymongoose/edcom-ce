# DMARC source identification — 14 November 2026

## Implementation

Each reported source has a “Look up this server” control. It requests public reverse DNS and RIPEstat network-registration clues only when clicked. Results distinguish missing records from temporary failures, show when checked, and link to the selected IP's full RIPEstat record. Hostnames are plain text rather than inferred website links; registered network ownership does not establish who sent the mail. Successful in-memory lookups may be reused for one hour; partial failures for one minute. No database cache or migration is introduced.

The cookie-authenticated endpoint accepts only public canonical IPv4/IPv6 addresses present in the selected customer's saved reports. It checks account ownership before lookup/cache access and rejects API-key access, arbitrary queries, private/reserved/multicast addresses and zone identifiers. Outbound traffic is limited to configured DNS and a fixed HTTPS RIPEstat endpoint, without redirects or visits to reported IPs, PTR names or returned registry links. HTTP response size, DNS/HTTP timeouts, concurrency and cache entries are bounded. Personal registry contact fields are omitted. Rendered values are escaped; the external link uses a fixed RIPEstat origin with noopener/noreferrer.

Added the missing customer Reports → DMARC reports destination and correct Reports highlighting, retaining administrator Domains highlighting. Lookup results are cleared on account/IP change; late results after navigation/unmount are ignored. No automatic DNS, sender approval, unsubscribe, consent or mailbox changes occur.

## Local verification

- 77 isolated backend tests passed across source lookup, report insights/settings, managed reception and mailbox processing. Includes actual HTTP account isolation, valid impersonation, API-key denial, public IPv4/IPv6, private/invalid input, cache bounds/expiry, concurrency rejection, malformed/oversized/redirect/timeout responses and DNS failure distinction.
- 31 focused frontend/navigation tests passed, including on-demand requests only, retry/failure display, safe text and links, duplicate clicks and stale-account/unmount response handling.
- Real services: 8.8.8.8 returned dns.google / Google LLC; actual report source 13.42.61.32 returned euw2.cloud-sec-av.com / Amazon Technologies Inc. Only public IPs were submitted to the registry service.
- Actual local Chrome: administrator impersonated owned disabled report fixture; Reports → DMARC reports preserved the selected account. Clicking lookup produced dns.google / Google LLC through authenticated HTTP. The external link opened RIPEstat's matching 8.8.8.8 page with matching hostname/provider. Desktop and iPhone SE 375 × 667 result layout inspected. The development console's existing SockJS unload-policy warning is separate from production acceptance.
- Source checks and git diff whitespace checks passed. vexp is indexed to Beacon rather than EDCOM; actual EDCOM source and Docker tests are authoritative.

## Deployment gates

Pending at candidate creation: full server release checks, exact public assets before/after activation, real live Chrome lookup/navigation/console checks, runtime/retention readback and owned local fixture cleanup. This feature adds read-only API queries and volatile memory only; it does not change database data/schema, sending or startup tasks. Use the supported no-backup release path with all other compatibility, asset and acceptance gates retained.

Technical references: RIPEstat Whois API https://stat.ripe.net/docs/data-api/api-endpoints/whois and dnspython resolver timeout documentation https://dnspython.readthedocs.io/en/latest/resolver-class.html .
