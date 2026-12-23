// Turns technical AEGIS codes into clear, everyday English for operators.

export function parseUtcDate(ts) {
  if (!ts) return new Date();
  if (ts instanceof Date) return ts;
  const s = String(ts).trim();
  // SQLite returns naive ISO strings in UTC (e.g. "2026-12-23T11:20:00");
  // append 'Z' so JavaScript doesn't misread them as local time (e.g. "5h ago" in IST).
  const hasTz = /[zZ]$|[+-]\d{2}:?\d{2}$/.test(s);
  const normalized = hasTz ? s : `${s.replace(' ', 'T')}Z`;
  const d = new Date(normalized);
  return Number.isNaN(d.getTime()) ? new Date(s) : d;
}

export function formatRelativeTime(ts) {
  const sec = Math.max(0, Math.floor((Date.now() - parseUtcDate(ts).getTime()) / 1000));
  if (sec < 10) return 'Just now';
  if (sec < 60) return `${sec}s ago`;
  const min = Math.floor(sec / 60);
  if (min < 60) return `${min}m ago`;
  const hr = Math.floor(min / 60);
  if (hr < 24) return `${hr}h ago`;
  const days = Math.floor(hr / 24);
  return `${days}d ago`;
}

export function formatLocalTime(ts) {
  return parseUtcDate(ts).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
}

export function formatLocalDateTime(ts) {
  return parseUtcDate(ts).toLocaleString([], {
    month: 'short',
    day: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  });
}

export const ACTIVITY_INFO = {
  WEAPON_DETECTED: {
    title: 'Weapon Spotted',
    summary: 'A sharp or blunt weapon was detected near a person.',
  },
  FIRE_OR_SMOKE_DETECTED: {
    title: 'Fire or Smoke Detected',
    summary: 'Possible fire or smoke was spotted on this camera.',
  },
  THEFT_SNATCH_AND_RUN: {
    title: 'Possible Bag Snatch / Theft',
    summary: 'Someone quickly took a bag or item that belonged to someone else and moved away.',
  },
  OBJECT_DISPLACEMENT_THEFT: {
    title: 'Item Moved by Another Person',
    summary: 'A bag or package was moved from its spot by someone other than its owner.',
  },
  PICKPOCKET_PROXIMITY: {
    title: 'Possible Pickpocketing',
    summary: "One person's hand moved close to another person's body or pocket.",
  },
  CONCEALMENT_SUSPECTED: {
    title: 'Possible Hiding of Item',
    summary: 'Someone kept a hand near their waist or pocket while looking around nervously.',
  },
  BREAK_IN_PRYING: {
    title: 'Possible Forced Entry',
    summary: 'Someone is crouched near a restricted entry making repeated hand movements.',
  },
  SURRENDER_OR_HOLDUP: {
    title: 'Hands Raised (Possible Holdup)',
    summary: 'Someone is holding both hands high up while another person is right next to them.',
  },
  ALTERCATION_SUSPECTED: {
    title: 'Possible Fight or Argument',
    summary: 'Two people are very close together with fast, agitated arm movements.',
  },
  RAPID_COLLAPSE: {
    title: 'Person Collapsed Suddenly',
    summary: 'Someone dropped to the ground quickly — check for injury or assault immediately.',
  },
  PERSON_DOWN: {
    title: 'Person Lying on Ground',
    summary: 'A person appears to be down or collapsed on this camera.',
  },
  PERIMETER_BREACH: {
    title: 'Restricted Area Breach',
    summary: 'Someone entered a critical no-entry zone.',
  },
  UNAUTHORIZED_ENTRY: {
    title: 'Unauthorized Entry',
    summary: 'Someone entered a restricted area without clearance.',
  },
  TAILGATING_SUSPECTED: {
    title: 'Two People Entered Together',
    summary: 'Two people entered a restricted area back-to-back within seconds.',
  },
  UNATTENDED_OBJECT: {
    title: 'Unattended Bag / Package',
    summary: 'A bag or item was left alone with no owner nearby.',
  },
  FLEEING_SCENE: {
    title: 'Person Running Away',
    summary: 'Someone suddenly started moving much faster than normal, as if fleeing.',
  },
  UNUSUAL_MOVEMENT: {
    title: 'Fast Movement / Running',
    summary: 'Someone is running or moving very quickly across the camera view.',
  },
  SUSPICIOUS_RECONNAISSANCE: {
    title: 'Looking Around Repeatedly',
    summary: 'Someone kept glancing left and right several times, as if checking the area.',
  },
  PROLONGED_CASING: {
    title: 'Watching the Area Closely',
    summary: 'Someone stayed in the same spot for a long time while repeatedly looking around.',
  },
  CROWD_GATHERING: {
    title: 'Group Gathering',
    summary: 'Three or more people are standing close together in one spot.',
  },
  CROUCHING_STEALTH: {
    title: 'Person Crouching Low',
    summary: 'Someone is crouching or ducking down out of normal standing height.',
  },
  PHONE_RECORDING_SUSPECTED: {
    title: 'Phone Being Held / Used',
    summary: 'A mobile phone was spotted — check if authorized or recording.',
  },
  HANDS_RAISED: {
    title: 'Both Hands Raised',
    summary: 'Someone is holding both hands up above their shoulders.',
  },
  ARM_EXTENDED: {
    title: 'Arm Reaching Out',
    summary: 'Someone is holding an arm stretched outward.',
  },
  LOITERING: {
    title: 'Staying in Area Too Long',
    summary: 'Someone has stayed in a monitored zone longer than expected.',
  },
  CROSS_CAMERA_EVASION: {
    title: 'Tracked Across Cameras',
    summary: 'A person seen on another camera just entered a restricted area here.',
  },
  CAMERA_TAMPERING: {
    title: 'Camera Blocked or Frozen',
    summary: 'This camera image looks covered, blinded by bright light, or frozen.',
  },
};

export const UNIT_LABELS = {
  EOD_BOMB_DISPOSAL_SQUAD: 'Bomb Disposal Team',
  FIRE_AND_EMERGENCY_UNIT: 'Fire & Emergency Team',
  TECHNICAL_SECURITY_UNIT: 'Camera Tech Team',
  QRF_AND_MEDICAL_TEAM: 'Quick Response & Medical',
  QRF_RAPID_RESPONSE_TEAM: 'Quick Response Team',
  SECURITY_INTERCEPTION_PATROL: 'Security Patrol',
  SECTOR_COMMAND_DUTY_OFFICER: 'Duty Officer',
  PERIMETER_PATROL_SENTRY: 'Area Guard',
};

export const BEHAVIOR_LABELS = {
  STANDING: 'Standing',
  WALKING: 'Walking',
  SPRINTING: 'Running',
  LOITERING: 'Waiting / Lingering',
  PACING_ERRATIC: 'Pacing Back & Forth',
  RECON_SCANNING: 'Looking Around',
  CROUCHING: 'Crouching',
  HANDS_RAISED: 'Hands Up',
  HAND_RAISED: 'Hand Raised',
  ARM_EXTENDED: 'Arm Out',
  LEANING_LOW: 'Leaning Low',
  PERSON_DOWN: 'Down / Fallen',
};

export function humanizeZone(zoneName) {
  if (!zoneName || zoneName === 'Active Field of View') return 'Open camera view';
  if (zoneName === 'Optical Sensor') return 'Camera lens';
  return zoneName;
}

export function extractActivityKey(title = '') {
  const cleaned = title.replace(/^\[.*?\]\s*/, '').split('—')[0].trim().toUpperCase().replace(/\s+/g, '_');
  if (ACTIVITY_INFO[cleaned]) return cleaned;
  return Object.keys(ACTIVITY_INFO).find((k) => cleaned.includes(k)) || '';
}

export function humanizeAlert(al) {
  const key = extractActivityKey(al.title || '');
  const info = ACTIVITY_INFO[key];
  const rawTitle = (al.title || '').replace(/^\[.*?\]\s*/, '').split('—')[0].trim();
  const prettyTitle = info?.title || rawTitle.toLowerCase().replace(/\b\w/g, (c) => c.toUpperCase());

  // Strip technical "GLB-P-123" / "GLB-O-060" codes from the main human sentence
  const hasTechIds = /GLB-[PVO]-\d+/i.test(al.message || '');
  const summary = info?.summary || (hasTechIds ? al.message.replace(/GLB-([PVO])-(\d+)/gi, (_, t, n) => (t.toUpperCase() === 'V' ? `Vehicle #${n}` : `Person #${n}`)) : al.message);

  // Extract zone name from title if present, e.g. "(Active Field of View)"
  const zoneMatch = (al.title || '').match(/\(([^)]+)\)\s*$/);
  const zone = humanizeZone(zoneMatch ? zoneMatch[1] : '');

  const unitLabel = UNIT_LABELS[al.recipient_unit] || (al.recipient_unit || '').replace(/_/g, ' ').toLowerCase().replace(/\b\w/g, (c) => c.toUpperCase());

  return {
    title: prettyTitle,
    summary,
    zone,
    unitLabel,
    timeAgo: formatRelativeTime(al.created_at),
    exactTime: formatLocalDateTime(al.created_at),
    technicalDetail: al.message,
  };
}
