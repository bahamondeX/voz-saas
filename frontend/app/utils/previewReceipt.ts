export type PreviewReceipt = { id: string; status: string; seconds: number | null };
export function receiptView(rows: PreviewReceipt[], sessionId: string) {
  const row = rows.find(item => item.id === sessionId);
  if (!row) return { status: 'pending' } as const;
  if (row.status === 'settled' && typeof row.seconds === 'number' && Number.isFinite(row.seconds) && row.seconds >= 0) {
    return { status: 'settled', seconds: row.seconds } as const;
  }
  if (row.status === 'failed' || row.status === 'cancelled' || row.status === 'expired') {
    return { status: 'closed' } as const;
  }
  return { status: 'pending' } as const;
}
