export function cleanSpeechParagraphs(text: string): string[] {
  return text
    .split(/\r?\n\s*\r?\n/)
    .map((paragraph) =>
      paragraph
        .split(/\r?\n/)
        .map((line) => line.replace(/^\s*[-*#>]+\s+/, '').replace(/\*\*/g, '').trim())
        .filter(Boolean)
        .join(' '),
    )
    .filter(Boolean);
}
