import es from '~/locales/es.json';
import en from '~/locales/en.json';

type Locale = 'es' | 'en';
type Theme = 'light' | 'dark';
const messages = { es, en } satisfies Record<Locale, Record<string, string>>;

export function useStudioPreferences() {
  const locale = useState<Locale>('studio:locale', () => {
    if (!import.meta.client) return 'es';
    try { if (localStorage.getItem('voz:locale') === 'en') return 'en'; } catch { /* Use the initial language. */ }
    return 'es';
  });
  const theme = useState<Theme>('studio:theme', () =>
    import.meta.client && document.documentElement.classList.contains('dark') ? 'dark' : 'light');

  function setLocale(value: Locale) {
    locale.value = value;
    document.documentElement.lang = value;
    try { localStorage.setItem('voz:locale', value); } catch { /* Keep the current preference. */ }
  }

  function setTheme(value: Theme) {
    theme.value = value;
    document.documentElement.classList.toggle('dark', value === 'dark');
    try { localStorage.setItem('voz:theme', value); } catch { /* Keep the current preference. */ }
  }

  function t(key: string, values: Record<string, string | number> = {}) {
    const phrase = (messages[locale.value] as Record<string, string>)[key] ?? key;
    return phrase.replace(/\{(\w+)\}/g, (match, name: string) => String(values[name] ?? match));
  }

  return { locale, theme, setLocale, setTheme, t };
}
