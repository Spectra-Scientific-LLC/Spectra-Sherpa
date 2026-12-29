# LLM Provider Extension

!!! abstract "Summary"
    For deployers: the contract for connecting an AI provider. The open-source package defines the interface; it does not ship a managed AI service.

The OSS package defines the AI provider contract. It does not ship a managed LLM service.

## Extension Responsibility

An extension provider can register Advisor behavior, tool access, model catalogs, and authorization policy. When no provider is registered, OSS routes should report that AI is unavailable rather than pretending a model is configured.

## Documentation Boundary

Cloud user docs explain how Advisor and Guidance feel to users. Developer docs explain the contract shape for extension authors.

## Chat model list

`src/spectra_sherpa/data/chat_models_v1.json` lists the chat providers and the
models offered in this release. The backend, **Settings → API keys** and the
default server catalog all read it. A user can always type another name or press
the refresh button to read the provider's own list.

Refresh the file for every release:

1. Open each provider's `source_url` and its deprecation page.
2. Update `models`. Put `default_model` on a current, low-cost model.
3. Set `request` to the lightest reasoning setting that the model accepts. Set
   `reasoning` to `true` when the model can still think before it answers, so
   that Sherpa reserves output for it.
4. Move a model that the provider shuts down to `retired`, with the last day it
   works and its replacement. Sherpa then replaces a saved name at that
   provider's own address only.
5. Set `reviewed` to the date you checked. Update the prices in
   `app/contracts/llm_catalog.py`.
6. Run `tests/test_chat_models.py`, then send one question to each provider for
   which you have a key.
