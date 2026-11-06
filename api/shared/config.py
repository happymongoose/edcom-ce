import os
import json

configfile = "/config/edcom.json"
if os.path.isfile(configfile):
    config = json.load(open((configfile)))

    appconfig = config.get("app", {})
    for key, value in appconfig.items():
        if key == "admin_url":
            os.environ["webroot"] = str(value)
        else:
            os.environ[key] = str(value)

    smtpconfig = config.get("smtprelay", {})
    os.environ["smtphost"] = smtpconfig.get("smtphost", "localhost")

# Production automation features are available by default. Explicit environment
# or app configuration values (including false) remain operator kill switches.
# Customer opt-ins and each automation's published/paused state are unchanged.
for flag in (
    "automation_processing_enabled",
    "automation_triggers_enabled",
    "automation_trigger_emission_enabled",
    "automation_segment_trigger_baseline_enabled",
    "automation_segment_trigger_diff_enabled",
):
    os.environ.setdefault(flag, "true")
