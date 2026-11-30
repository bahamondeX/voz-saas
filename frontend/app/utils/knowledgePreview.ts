export type KnowledgePreview = { text: string } | { image: string; pages: number; text: string } | { rows: string[][] };

export async function readKnowledgePreview(file: File, format: string): Promise<KnowledgePreview> {
  if (['txt', 'md', 'csv'].includes(format)) {
    return { text: (await file.slice(0, 1600).text()).slice(0, 500) };
  }
  const data = new Uint8Array(await file.arrayBuffer());
  if (format === 'pdf') {
    const { getDocument, GlobalWorkerOptions } = await import('pdfjs-dist');
    const worker = await import('pdfjs-dist/build/pdf.worker.min.mjs?url');
    GlobalWorkerOptions.workerSrc = worker.default;
    const task = getDocument({ data, enableXfa: false, maxImageSize: 16_000_000 });
    try {
      const pdf = await task.promise;
      const page = await pdf.getPage(1);
      const original = page.getViewport({ scale: 1 });
      const viewport = page.getViewport({ scale: Math.min(900 / original.width, 1100 / original.height) });
      const canvas = document.createElement('canvas');
      canvas.width = Math.ceil(viewport.width);
      canvas.height = Math.ceil(viewport.height);
      await page.render({ canvas, viewport }).promise;
      const content = await page.getTextContent();
      const text = content.items.flatMap(item => 'str' in item ? [item.str] : []).join(' ').slice(0, 500);
      return { image: canvas.toDataURL(), pages: pdf.numPages, text };
    } finally {
      await task.destroy();
    }
  }

  const { unzipSync, strFromU8 } = await import('fflate');
  const parts = unzipSync(data, {
    filter: entry => {
      const required = format === 'docx' ? entry.name === 'word/document.xml'
        : ['xl/workbook.xml', 'xl/_rels/workbook.xml.rels'].includes(entry.name);
      if (!required) return false;
      if (entry.originalSize > 4_000_000) throw Error('Preview exceeds XML limit');
      return true;
    },
  });
  function xml(bytes: Uint8Array | undefined) {
    if (!bytes) throw Error('Missing document preview data');
    const source = strFromU8(bytes);
    if (/<!DOCTYPE/i.test(source)) throw Error('Unsupported XML document');
    const parsed = new DOMParser().parseFromString(source, 'application/xml');
    if (parsed.querySelector('parsererror')) throw Error('Unreadable document');
    return parsed;
  }
  const elements = (node: Document | Element, name: string) => [...node.getElementsByTagNameNS('*', name)];
  const rawText = (node: Element) => elements(node, 't').map(text => text.textContent).join('');
  if (format === 'docx') {
    const doc = xml(parts['word/document.xml']);
    return { text: elements(doc, 'p').slice(0, 10).map(rawText).filter(Boolean).join('\n').slice(0, 1200) };
  }
  const first = elements(xml(parts['xl/workbook.xml']), 'sheet')[0];
  const rel = first?.getAttributeNS('http://schemas.openxmlformats.org/officeDocument/2006/relationships', 'id');
  const target = elements(xml(parts['xl/_rels/workbook.xml.rels']), 'Relationship')
    .find(item => item.getAttribute('Id') === rel && item.getAttribute('Type')?.endsWith('/worksheet'))?.getAttribute('Target');
  const path = target?.startsWith('/') ? target.slice(1) : 'xl/' + target;
  if (!/^xl\/worksheets\/[\w.-]+\.xml$/.test(path)) throw Error('Missing first sheet');
  const sheet = unzipSync(data, {
    filter: entry => {
      if (entry.name !== path && entry.name !== 'xl/sharedStrings.xml') return false;
      if (entry.originalSize > 4_000_000) throw Error('Preview exceeds XML limit');
      return true;
    },
  });
  const strings = sheet['xl/sharedStrings.xml'] ? elements(xml(sheet['xl/sharedStrings.xml']), 'si') : [];
  const rows = elements(xml(sheet[path]), 'row').slice(0, 8).map(row => {
    const values = Array<string>(8).fill('');
    for (const cell of elements(row, 'c')) {
      const column = /^([A-H])\d+$/.exec(cell.getAttribute('r') ?? '')?.[1];
      if (!column) continue;
      const value = elements(cell, 'v')[0]?.textContent ?? '';
      const type = cell.getAttribute('t');
      const text = type === 's' ? strings[Number(value)] && rawText(strings[Number(value)]!)
        : type === 'inlineStr' ? rawText(cell) : value;
      values[column.charCodeAt(0) - 65] = (text ?? '').slice(0, 160);
    }
    return values;
  });
  const lastColumn = Math.max(1, ...rows.map(row => row.reduce((last, value, index) => value ? index + 1 : last, 0)));
  return { rows: rows.map(row => row.slice(0, lastColumn)) };
}
