import assert from 'node:assert/strict';
import test from 'node:test';

import { cleanSpeechParagraphs } from '../src/speechText.ts';

test('speech cleaning removes list and bold markers without changing medicine digits', () => {
  assert.deepEqual(cleanSpeechParagraphs('- **Metformin** 500 mg'), ['Metformin 500 mg']);
});

test('speech cleaning speaks non-empty paragraphs separately', () => {
  assert.deepEqual(
    cleanSpeechParagraphs('## Morning\n- Metformin 500 mg\n\n> Take with food.'),
    ['Morning Metformin 500 mg', 'Take with food.'],
  );
});
