# Public DMARC aggregate regression samples

Vendored unchanged from domainaware/parsedmarc at the exact commit in manifest.json, under its Apache-2.0 licence (LICENSE retained). Each source URL, SHA256 and classification is recorded. These20 upstream fixtures include anonymised/provider-labelled samples and deliberately invalid inputs; they are not20 independently authenticated provider messages. Automated aggregate content only; no EDCOM customer mail or credentials.

Expected results are frozen independently of api/dmarc_parser.py. Generated packaging variations are explicitly synthetic and preserve decoded XML; they do not inflate the count of real samples. See dev/build_dmarc_corpus.py. Public inputs remain untrusted: do not render HTML or run attachment contents.
