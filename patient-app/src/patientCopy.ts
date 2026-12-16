/**
 * The checker writes for a clinician: "Checker could not trace X". A patient
 * reading the held screen needs the same fact in their own voice, without the
 * machine as the subject. Nothing is dropped: each line still says what could
 * not be confirmed, and the quoted fragment stays quoted.
 */
export function patientFlagText(flag: string): string {
  const quoted = flag.match(/"([^"]+)"/)?.[1];
  const detail = flag.split(':').slice(1).join(':').trim().replace(/\.$/, '');

  if (/could not trace/i.test(flag)) {
    return quoted
      ? `We could not find "${quoted}" in your discharge summary, so this part of your plan is not confirmed.`
      : 'We could not find one part of this plan in your discharge summary, so it is not confirmed.';
  }
  if (/unverified content/i.test(flag)) {
    return quoted
      ? `Your plan mentions ${quoted}, and that does not appear in your discharge summary.`
      : 'Your plan mentions something that does not appear in your discharge summary.';
  }
  if (/unused safety instruction/i.test(flag)) {
    return detail
      ? `Your discharge summary has a safety instruction that is not in this plan yet: ${detail}.`
      : 'Your discharge summary has a safety instruction that is not in this plan yet.';
  }
  if (/was not used in the plan/i.test(flag)) {
    const subject = flag.match(/about (.+?) (?:was|is) not used/i)?.[1];
    return subject
      ? `A line about ${subject} in your discharge summary has not been used in this plan yet.`
      : 'A line in your discharge summary has not been used in this plan yet.';
  }
  return 'One part of this plan has not been confirmed against your discharge summary yet.';
}
