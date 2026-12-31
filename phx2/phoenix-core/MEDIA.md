# Media authorization and provider interface

The media coordinator in `app/media_core/media_generator.py` is a client-side
helper. It does not configure or call any real generation service by itself.
A real provider must be explicitly supplied with an authenticated policy client.
Remote policy URLs require HTTPS; HTTP is allowed only for loopback development.
The user prompt and media kind are transmitted to the policy server for safety
and quota authorization. The generated file and client history are kept locally,
not sent by this helper. A provider may have its own data handling terms.

- Only an explicit HTTP 200 object with `status: "authorized"` and the matching
  modality is accepted. Missing/malformed responses, redirects, absent tokens,
  and denied requests fail closed.
- The dummy fixture is only available when explicitly selected with
  `enforce_server_policy=False`. It produces a `.fixture` non-media marker, never an approved
  generation result, never consumes server quota, and does not save test prompts.
  No real provider may use this bypass.
- Output filenames must be basenames in the selected output folder with the
  expected extension; existing paths and symlinks are refused. Returned paths
  are checked. Providers must be trusted code: this is not a filesystem sandbox.
- The server currently charges quota at authorization, even when generation
  later fails. The separate `phoenix-client/media/media_pipeline.py` provider
  protocol, safety/consent interface, genuine generation APIs, output content
  verification, robust guardrails, and server-side backup limits still need review.
- All regression tests use mock policy responses and synthetic fixture bytes;
  no live media provider or external credentials were used.
