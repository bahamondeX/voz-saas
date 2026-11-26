export const productViews = ['documentos', 'academia', 'asistente', 'conocimiento', 'numeros', 'conexiones', 'herramientas'] as const;
export type ProductView = typeof productViews[number];

export function productView(value: unknown): ProductView | undefined {
  return typeof value === 'string' && productViews.includes(value as ProductView) ? value as ProductView : undefined;
}

export function productDestination(value: unknown) {
  const view = productView(value);
  return view ? '/panel?vista=' + view : '/panel';
}
