import type { PatientLanguage } from '../demoAccounts';
import type { PatientBundle } from '../types/carePlan';

function englishPlanFromFields(bundle: PatientBundle) {
  const sections = [`Diagnosis: ${bundle.diagnosisSummary.text}`];

  if (bundle.medications.length) {
    sections.push('\nYour medicines');
    for (const medicine of bundle.medications) {
      const purpose = medicine.plain_language_purpose
        ? ` (${medicine.plain_language_purpose})`
        : '';
      const details = [
        medicine.dose,
        medicine.route,
        medicine.frequency,
        medicine.explicit_times?.length ? `at ${medicine.explicit_times.join(', ')}` : null,
        medicine.with_food === true
          ? 'with food'
          : medicine.with_food === false
            ? 'without food'
            : null,
        medicine.duration_text ??
          (medicine.duration_days !== null ? `for ${medicine.duration_days} days` : null),
      ].filter((part): part is string => Boolean(part));
      sections.push(
        details.length
          ? `- ${medicine.name}${purpose}: Take ${details.join(' ')}.`
          : `- ${medicine.name}${purpose}.`,
      );
    }
  }

  if (bundle.stopMedicines.length) {
    sections.push('\nMedicines to stop');
    sections.push(...bundle.stopMedicines.map((item) => `- ${item.text || item.source_quote}`));
  }
  if (bundle.allergies?.length) {
    sections.push('\nAllergies');
    sections.push(...bundle.allergies.map((item) => `- ${item.text}`));
  }
  if (bundle.restrictions?.length) {
    sections.push('\nRestrictions');
    sections.push(...bundle.restrictions.map((item) => `- ${item.text}`));
  }
  if (bundle.continuePreviousMedications) {
    sections.push('\nContinue previous medicines');
    sections.push('- Continue the medicines you were already taking as before.');
  }
  const patientWarnings = bundle.warnings.filter((item) => item.diagnostic !== true);
  if (patientWarnings.length) {
    sections.push('\nWatch out for');
    sections.push(...patientWarnings.map((item) => `- ${item.text}`));
  }
  if (bundle.followUps.length) {
    sections.push('\nYour next visit');
    for (const item of bundle.followUps) {
      const line = [item.when, item.instruction].filter(Boolean).join(': ');
      const bring = item.bring?.length ? ` Bring: ${item.bring.join(', ')}.` : '';
      sections.push(`- ${line}${bring}`);
    }
  }
  if (bundle.woundCare.length) {
    sections.push('\nWound care');
    sections.push(...bundle.woundCare.map((item) => `- ${item.text}`));
  }
  if (bundle.diet.length) {
    sections.push('\nDiet');
    sections.push(...bundle.diet.map((item) => `- ${item.text}`));
  }
  const activityItems = [...(bundle.activity ?? []), ...bundle.lifestyleAdvice];
  if (activityItems.length) {
    sections.push('\nActivity & lifestyle');
    sections.push(...activityItems.map((item) => `- ${item.text}`));
  }
  if (bundle.instructions.length) {
    sections.push('\nGeneral instructions');
    sections.push(...bundle.instructions.map((item) => `- ${item.text}`));
  }
  if (bundle.otherAdvice?.length) {
    sections.push('\nOther advice');
    sections.push(...bundle.otherAdvice.map((item) => `- ${item.text}`));
  }
  if (bundle.conditionOnDischarge?.length) {
    sections.push('\nCondition on discharge');
    sections.push(...bundle.conditionOnDischarge.map((item) => `- ${item.text}`));
  }

  return sections.join('\n');
}

export function planTextInLanguage(
  bundle: PatientBundle,
  language: PatientLanguage,
): string | undefined {
  const explicitText = language === 'te' ? bundle.patientTextTe : bundle.patientTextEn;
  if (explicitText) {
    return explicitText;
  }
  if (bundle.language === language && bundle.patientText) {
    return bundle.patientText;
  }
  return language === 'en' ? englishPlanFromFields(bundle) : undefined;
}
