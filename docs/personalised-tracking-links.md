# Personalised tracking links

Velocity URL-encodes customer-field values inside EDCOM-generated tracking parameters and again when inserting them into a destination query component. This preserves plus-addresses, Unicode, ampersands, percent signs and other reserved characters through both URL layers. Ordinary HTML substitutions retain HTML escaping; headers and existing path/whole-URL substitutions keep their established behavior.

Regression coverage includes the actual redirect handler, single-pass field rendering, repeated template compilation, default-field syntax, ordinary HTML escaping and non-query compatibility. The isolated exact-binary acceptance fixture sends a normal encoded audience through SMTP, extracts the received link and verifies both its parameters and the actual redirect destination without requesting that external destination.

The original handler and original executable fail the corresponding regressions. Previously delivered links whose outer query parameters were already ambiguous cannot be repaired by rebuilding future messages. Existing correctly formed links remain supported. Do not describe this as retroactive repair of every old personalised URL or cached redirect.
