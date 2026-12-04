const accents: Record<string, string> = {
  'google-calendar': '#4285f4', 'google-sheets': '#0f9d58', gmail: '#ea4335', 'google-drive': '#34a853',
  'google-docs': '#4285f4', 'google-slides': '#f4b400', 'google-tasks': '#4285f4', 'google-meet': '#00897b',
  hubspot: '#ff7a59', zendesk: '#22848b', slack: '#611f69', shopify: '#95bf47', pipedrive: '#5b8770',
  intercom: '#286efa', freshdesk: '#25c16f', notion: '#85858a', linear: '#7d87f1', airtable: '#15a6dd',
  stripe: '#635bff', telegram: '#26a5e4', salesforce: '#00a1e0', 'quickbooks-online': '#2ca01c', docusign: '#4c00ff', whatsapp: '#12805c',
  servicedesk: '#0083c4', asana: '#f36b7f', calendly: '#006bff', zoom: '#0b5cff', woocommerce: '#96588a',
};

export function brandAccent(id: string) {
  return accents[id];
}
