export type VoiceLanguage = { language: string; accent?: string; locale?: string; previewUrl?: string | null };
export type CatalogVoice = {
  id: string;
  name: string;
  languages: VoiceLanguage[];
  descriptionEs?: string | null;
  description?: string | null;
  labels?: Record<string, string>;
  previewUrl?: string | null;
};

const languages = new Intl.DisplayNames(['es'], { type: 'language', fallback: 'none' });
const regions = new Intl.DisplayNames(['es'], { type: 'region', fallback: 'none' });
const accents: Record<string, string> = {
  'latin american': 'Acento latinoamericano', mexican: 'Acento mexicano', peruvian: 'Acento peruano',
  colombian: 'Acento colombiano', castilian: 'Acento castellano', american: 'Acento estadounidense',
  british: 'Acento británico', australian: 'Acento australiano', brazilian: 'Acento brasileño',
  neutral: 'Acento neutro', standard: 'Acento estándar',
};
const useCases: Record<string, string> = {
  conversational: 'para conversación', informative_educational: 'para contenido educativo e informativo',
  narrative_story: 'para narraciones', advertisement: 'para anuncios', social_media: 'para redes sociales',
  entertainment_tv: 'para entretenimiento', characters_animation: 'para personajes y animación',
};
const descriptors: Record<string, string> = {
  calm: 'tranquilo', casual: 'informal', professional: 'profesional', upbeat: 'animado',
  formal: 'formal', confident: 'seguro', mature: 'maduro', chill: 'relajado', rough: 'áspero',
  sassy: 'atrevido', hyped: 'entusiasta', crisp: 'nítido', classy: 'elegante', cute: 'tierno',
};

export function languageName(code: string) {
  try {
    const name = languages.of(code) || code;
    return name.charAt(0).toLocaleUpperCase('es') + name.slice(1);
  }
  catch { return code; }
}

export function languageLabel({ language, accent, locale }: VoiceLanguage) {
  let region = '';
  let regionName = '';
  try {
    region = locale ? (new Intl.Locale(locale).region || '') : '';
    regionName = region ? (regions.of(region) || '') : '';
  } catch { /* provider locale is optional */ }
  const flag = /^[A-Z]{2}$/.test(region)
    ? String.fromCodePoint(...Array.from(region, char => 127397 + char.charCodeAt(0)))
    : '🌐';
  const variant = regionName || accents[accent?.trim().toLowerCase() || ''];
  return { flag, text: [languageName(language), variant].filter(Boolean).join(' · ') };
}

export function voiceDescription(voice: CatalogVoice) {
  if (voice.descriptionEs) return voice.descriptionEs;
  const tone = descriptors[voice.labels?.descriptive || ''];
  const use = useCases[voice.labels?.use_case || ''];
  if (tone) return 'Voz de estilo ' + tone + (use ? ', ' + use : '') + '.';
  if (use) return 'Voz ' + use + '.';
  return 'Escucha la muestra para conocer su tono y ritmo.';
}

export function matchingVoiceVariants(voice: CatalogVoice, language: string) {
  if (!language) return [];
  return voice.languages.filter(variant =>
    [variant.language, variant.language.split('-')[0], variant.locale].includes(language),
  );
}

export function preferredVoiceVariant(voice: CatalogVoice, language: string, selected?: VoiceLanguage) {
  const matches = matchingVoiceVariants(voice, language);
  const chosen = selected && matches.find(variant =>
    variant.language === selected.language && variant.locale === selected.locale && variant.accent === selected.accent,
  );
  return chosen || matches.find(variant => variant.previewUrl) || matches[0];
}

export function voicePreviewUrl(voice: CatalogVoice, language: string, selected?: VoiceLanguage) {
  return preferredVoiceVariant(voice, language, selected)?.previewUrl || voice.previewUrl || null;
}
