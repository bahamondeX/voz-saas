type CatalogPage<T> = { items: T[]; nextCursor: string | null };

export function useCursorCatalog<T>(fetchPage: (cursor: string | null, signal: AbortSignal) => Promise<CatalogPage<T>>) {
  const pages = shallowRef<CatalogPage<T>[]>([]);
  const index = ref(0);
  const loading = ref(false);
  const failure = ref('');
  const expired = ref(false);
  const page = computed(() => pages.value[index.value]);
  const hasNext = computed(() => Boolean(page.value?.nextCursor));
  let current: AbortController | undefined;

  async function move(target: number, reset = false) {
    if (reset) {
      current?.abort();
      pages.value = [];
      index.value = 0;
    } else if (loading.value || target < 0) return;
    failure.value = '';
    expired.value = false;
    if (pages.value[target]) {
      index.value = target;
      return;
    }
    const controller = new AbortController();
    current = controller;
    loading.value = true;
    let cursor = target === 0 ? null : (page.value?.nextCursor || null);
    const visited = new Set<string>();
    try {
      while (true) {
        const result = await fetchPage(cursor, controller.signal);
        if (controller.signal.aborted) return;
        if (result.items.length || !result.nextCursor) {
          if (result.items.length || target === 0) {
            pages.value = [...pages.value, result];
            index.value = target;
          } else {
            pages.value = pages.value.map((entry, position) => position === index.value
              ? { ...entry, nextCursor: null } : entry);
          }
          return;
        }
        if (visited.has(result.nextCursor) || cursor === result.nextCursor) {
          throw new Error('El proveedor no confirmó la página siguiente.');
        }
        visited.add(result.nextCursor);
        cursor = result.nextCursor;
      }
    } catch (cause) {
      if (controller.signal.aborted) return;
      const detail = cause instanceof Error ? cause.message : '';
      expired.value = /venció/.test(detail);
      failure.value = detail || 'No pudimos cargar el catálogo.';
    } finally {
      if (current === controller) loading.value = false;
    }
  }

  function open() {
    if (!pages.value.length && !loading.value) void move(0);
  }

  onBeforeUnmount(() => current?.abort());
  return {
    items: computed(() => page.value?.items || []),
    pageNumber: computed(() => index.value + 1),
    hasPrevious: computed(() => index.value > 0),
    hasNext, loading, failure, expired,
    open,
    reset: () => move(0, true),
    previous: () => move(index.value - 1),
    next: () => move(index.value + 1),
    retry: () => move(page.value ? index.value + 1 : 0),
  };
}
