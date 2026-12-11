# Voz Studio Lightsail cutover

The host move preserved Sites v37 and the established hostname and OAuth callback. This branch records the Compose recipe and image identities. Deployments remain operator-driven.

| Component | Source revision | Verified local image ID |
| --- | --- | --- |
| API | `681a2f35de0300216527a46cb8b2ae32d71c6072` | `sha256:899992273b089d9af2e0160a73830d9bf8db8f9b3ff3d59eefed8b00c67f5867` |
| Nitro Auth | `681a2f35de0300216527a46cb8b2ae32d71c6072` | `sha256:c0a6bf22c888ed351af4a11dec9f62cbcac5a245396c9bfb83d6f55bf152b1d2` |
| Commerce worker, held | `e3707443a37df4d57d35a9685fe48cda4fda3fe7` | `sha256:729bf271b79ba64eebc3a341d33557f61200a6a793cfeb311ce87e5357459c58` |

The API and worker were built for linux/amd64 from clean Git contexts and the pinned Python lockfile, with uv confined to the build stage. Auth was built with Node 24.22.1 on ARM64 from the Git npm lock, then its checked Nitro output was assembled into a pinned linux/amd64 Node runtime. The deployed identities above describe already verified artifacts. Docker image IDs and registry manifest digests are distinct. Load the verified artifacts and compare their IDs before starting.

From `deploy/`, validate the existing production runtime inputs without rendering the merged configuration:

```sh
docker compose --profile ob-auth --env-file .env -f compose.yml \
  -f lightsail-active.compose.yml config --quiet
```

Run the same Compose command under the operator-confirmed project name. The restored PostgreSQL 17.9 volume must already exist and match the approved project and restore receipt. For the cutover start, use `up -d --no-deps --no-build --pull never api auth caddy` only after DB readiness and active-volume checks. Caddy publishes only IPv4 TCP 443 and uses the provisioned certificate. Runtime environment and TLS files are operator-managed inputs. Keep the worker profile inactive. The initial overlay disables Microsoft commerce and Twilio welcome calls.

Recorded after the route moved: Sites panel returned 200, API health returned 200, the public request without a proxy credential returned the expected 403, and the anonymous Auth session returned 200. Google login remains a separate check before retiring the old host.

Before allowing a return to the old host, establish which database accepted writes. If the new host may have accepted a write, preserve and reconcile its current PostgreSQL state before moving traffic back. Keep the old host available until that path and the Google smoke are complete.
