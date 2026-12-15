import type { PatientBundle } from '@/types/carePlan';
import type { PatientLanguage } from '@/demoAccounts';

function englishPlanFromFields(bundle: PatientBundle) {
  const sections = [`Diagnosis: ${bundle.diagnosisSummary.text}`];

  if (bundle.medications.length) {
    sections.push('\nYour medicines');
    for (const medicine of bundle.medications) {
      const details = [
        medicine.dose,
        medicine.route,
        medicine.frequency,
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
          ? `- ${medicine.name}: Take ${details.join(' ')}.`
          : `- ${medicine.name}.`,
      );
    }
  }

  if (bundle.stopMedicines.length) {
    sections.push('\nMedicines to stop');
    sections.push(...bundle.stopMedicines.map((item) => `- ${item.source_quote}`));
  }
  if (bundle.continuePreviousMedications) {
    sections.push('\nContinue previous medicines');
    sections.push('- Continue the medicines you were already taking as before.');
  }
  if (bundle.warnings.length) {
    sections.push('\nWatch out for');
    sections.push(...bundle.warnings.map((item) => `- ${item.text}`));
  }
  if (bundle.followUps.length) {
    sections.push('\nYour next visit');
    sections.push(...bundle.followUps.map((item) => `- ${item.instruction}`));
  }
  if (bundle.woundCare.length) {
    sections.push('\nWound care');
    sections.push(...bundle.woundCare.map((item) => `- ${item.text}`));
  }
  const dailyAdvice = [...bundle.diet, ...bundle.instructions, ...bundle.lifestyleAdvice];
  if (dailyAdvice.length) {
    sections.push('\nDaily instructions');
    sections.push(...dailyAdvice.map((item) => `- ${item.text}`));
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
  if (bundle.language === language) {
    return bundle.patientText;
  }
  return language === 'en' ? englishPlanFromFields(bundle) : undefined;
}
