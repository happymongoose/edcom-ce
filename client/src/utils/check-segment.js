import {clickHistoryWindowError} from '../components/EmailClickHistoryFields';
function checkPart(p) {
  if ((p.addl || []).some(row => !checkPart(row))) return false;
  if (p.type === 'JourneyEngagement') return ['opened', 'not_opened', 'clicked', 'not_clicked'].includes(p.action) && ['automation', 'funnel'].includes(p.scope) && typeof p.journey_id === 'string' && !!p.journey_id.trim();
  if (p.type === 'MarketingClicks') return ['clicked', 'not_clicked'].includes(p.action) && !clickHistoryWindowError(p.lookback);
  if (p.type === 'Responses') {
    if (p.action !== 'sent' && p.action !== 'notsent' && p.timetype === 'inpast' && p.timenum === '')
      return false;
    if ((p.action === 'opencnt' || p.action === 'clickcnt') && p.cntvalue === '')
      return false;
  } else if (p.type === 'Group') {
    for (var i = 0; i < p.parts.length; i++) {
      if (!checkPart(p.parts[i]))
        return false;
    }
  }
  return true;
}

export default function checkSegment(s) {
  if (s.parts.length === 0)
    return false;

  if (s.subsettype === 'percent' && s.subsetpct === '')
    return false;
  if (s.subsettype === 'count' && s.subsetnum === '')
    return false;

  for (var i = 0; i < s.parts.length; i++) {
    if (!checkPart(s.parts[i]))
      return false;
  }

  return true;
}
