![VOZ · Your business, always connected](docs/assets/voz-readme-cover.png)

[Español](README.md) · **English** · [Folleto ES](docs/brochures/VOZ-Brochure-ES.pdf) · [Brochure EN](docs/brochures/VOZ-Brochure-EN.pdf)

# Voz Studio

Voz Studio brings together voice assistants, editable business documents and workspace-scoped integrations. Use the dashboard to configure an assistant, browse and listen to voice samples, test on the web and review history.

[**Open Voz Studio**](https://voz.oscarbahamonde.com/panel/) · [Getting-started guide (Spanish)](https://voz.oscarbahamonde.com/guia) · [Lab acceptance matrix (Spanish)](docs/aceptacion/proveedor-olas/matriz-maestra-20-voz-studio.md)

## Scope as of November 30, 2026

| Capability | Status |
| --- | --- |
| Studio and documents | The dashboard is live. The document lab creates editable Word quotes and PowerPoint proposals without buying a phone number. |
| Visible catalog | 22 integrations: 8 Google Workspace and 14 business apps. 6 more are shown as upcoming. Some connections require authorization or renewal. |
| 20 business integrations | Eight reads have live provider evidence in Voz Lab; the other 12 use fixtures or simulations. Freshdesk evidence is historical; API permission was disabled again. |
| Google Workspace | Five apps have separate live evidence. The verified Gmail draft was not sent. |
| Approval and isolation | Catalog write and send proposals remain local drafts with `sent=false` and `executed=false`. Tests from a second authenticated workspace return `409` without contacting the provider. |
| AI telephony | A managed pilot using Twilio and ElevenLabs. Number, agent, permissions and terms must be validated for each customer before use. |

Lab evidence does not activate integrations for all accounts. Stripe and Telegram remain simulated; payment-card details are never collected by voice. Microsoft is outside this catalog and current commercial scope.

## Development and documentation

```sh
npm run install:ci
npm run typecheck
npm run test:worker
npm run build
```

- [Voz Studio and acceptance criteria](docs/voz-studio.md)
- [Recovery and operations](docs/recuperacion-voz.md)
- [Catalog and acceptance tests](docs/catalogo-20-aceptacion.md)
- [Historical technical datasheet, November 2026 (PDF)](VOZ-Technical-Datasheet-EN.pdf): earlier architecture reference, not the current offer.
