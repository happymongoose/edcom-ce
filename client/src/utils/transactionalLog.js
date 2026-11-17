export function serializeDatetimeFilterValue(value) {
  if (!value) {
    return "";
  }

  const parsed = new Date(value);
  if (Number.isNaN(parsed.getTime())) {
    return value;
  }

  return parsed.toISOString();
}

export function transactionalOpened(record) {
  return Boolean(record.open || record.click);
}

export function transactionalStatus(record) {
  if (record.summary_status) return record.summary_status;
  if (record.complaint) return 'Complained';
  if (record.unsub) return 'Unsubscribed';
  if (record.event === 'Hard Bounce') return 'Bounced';
  if (record.status === 'Suppressed') return 'Suppressed';
  if (record.error || record.event === 'Error') return 'Error';
  if (record.event === 'Soft Bounce') return 'Soft bounced';
  if (record.delivery && record.delivery.state === 'deferred') return 'Deferred';
  if (record.click) return 'Clicked';
  if (record.open) return 'Opened';
  if (!record.event || record.event === 'Delivery' ||
      (record.delivery && record.delivery.state === 'delivered')) return 'Delivered';
  if (record.delivery) return 'Sending';
  if (record.event === 'Injection') return record.status === 'Sent' ? 'Sent' : 'Injected';
  return record.event;
}
