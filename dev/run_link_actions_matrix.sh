#!/bin/sh
# Docker CLI driver only. Each identity gets its own disposable DB/cache/runtime.
set -eu
for ui_kind in bulk funnel automation transactional; do
 UI_TRANSPORT=link-actions UI_LINK_ACTION_KIND="$ui_kind" sh dev/run_ui_backend_tests.sh > "/private/tmp/edcom-link-actions-$ui_kind.log" 2>&1
 printf 'Passed actual Native delivery and click actions: %s\n' "$ui_kind"
done
