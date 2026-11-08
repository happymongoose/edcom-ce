# Extended public DMARC regression corpus

300 distinct unchanged XML fixtures from danielsen/DmarcRua at fd60bebf228b25d1e03aba30fad0d3b826deeee9, under the retained MIT licence. The manifest records immutable source paths, URLs, sizes and SHA256 digests. Public samples have unverified origin; they are not authenticated original provider mail. No EDCOM customer mailbox content is included.

Selection inspected 3,174 distinct positive candidates, excluded 44 malformed or known-invalid candidates, and covered 91 top-reporter/namespace/policy/IP-version/row-count strata. The selected set has 74 distinct reporter values and 1,598 rows. It deliberately adds provider and structural variation rather than multiplying one document.

Expected facts were frozen with dev/build_dmarc_corpus.py:oracle, which does not import the production parser. Generated MIME wrappers are labelled synthetic. Test inputs never choose tenant identity or authorize actions. Never display upstream raw report content in the UI.

Manual conformance review found four nonconforming files outside the upstream known-invalid directory: three use none for aggregate SPF alignment and one misspells its namespace. Their exact rejection codes/reasons are frozen explicitly; parser boundaries were not relaxed to make these pass. RFC 9990 and legacy RFC 7489 define aggregate DMARC alignment as pass/fail.
