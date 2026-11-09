# Beacon managed DMARC handover follow-up — 8 November 2026

Beacon's published DMARC record is valid and still includes the two previous reporting destinations. EDCOM continues collecting the original inbox every two hours while the managed route waits for a genuine provider report.

The managed address is currently third in the reporting list. The reporting standard says destinations are evaluated in order and allows receivers to limit how many they support. Putting EDCOM first is therefore a useful precaution during handover. This is an inference from the standard, not proof that the current order caused the lack of a managed report. [RFC 9990, report delivery](https://www.rfc-editor.org/rfc/rfc9990.html#section-3.5)

When convenient, replace the value of Beacon's **single existing** `_dmarc` TXT record with:

    v=DMARC1; p=reject; rua=mailto:r-5aa1e2dc7de842b4d1ba436edb21a2b868ba65c458ed0117@dmarc.happymongoose.co.uk,mailto:8f1e1b710dbd.a@dmarcinput.com,mailto:dmarc@beaconschoolsupport.co.uk; ruf=mailto:8f1e1b710dbd.f@dmarcinput.com; pct=100

This only changes the order of the same three aggregate-report destinations. It preserves the existing rejection policy, failure-report destination and percentage. It does not change SPF, ActiveCampaign sending or the working original mailbox.

Do not remove old reporting destinations or disconnect the inbox yet. First verify public DNS, then confirm a genuine report reached Beacon's own managed route and was correctly attributed and deduplicated. A controlled burner transport test is a separate check.

No DNS changes were made autonomously for this recommendation.
