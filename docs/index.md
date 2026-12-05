---
title: Local-first code context for AI agents
description: Synapse MCP gives AI coding agents local code context to find definitions, trace calls, and cite source locations.
---

<section class="hero" aria-labelledby="headline">
  <div>
    <h1 id="headline">Give your agent a map of your code.</h1>
    <p>Synapse MCP indexes your repository locally so your coding agent can find definitions, trace calls, and cite the source behind its answers.</p>
    <div class="actions">
      <a class="button" href="#get-started-with-codex">Get started</a>
      <a href="#documentation">Explore the docs</a>
    </div>
  </div>
  <div class="example">
    <p class="label">Example · Python repository</p>
    <p>“Where does the API check whether I’m signed in?”</p>
    <ol role="list" aria-label="Example call chain">
      <li><code>get_account</code><small>api/routes.py:42</small></li>
      <li><code>require_session</code><small>auth/session.py:18</small></li>
      <li><code>verify_token</code><small>auth/tokens.py:31</small></li>
    </ol>
  </div>
</section>

## Get started with Codex

With Python 3.12+ and uv installed, run:

```sh
uv tool install locker-room-tools-synapse-mcp
synapse install codex
```

Restart Codex, open a repository, and ask which code calls a function you care about. Synapse builds the index on first use.

## Documentation

<div class="guides">
  <a href="{{ '/installation.html' | relative_url }}"><strong>Installation</strong><span>Find supported agents and configure Synapse.</span></a>
  <a href="{{ '/tools.html' | relative_url }}"><strong>MCP tools</strong><span>Explore navigation and the tool reference.</span></a>
  <a href="{{ '/architecture.html' | relative_url }}"><strong>Architecture</strong><span>Follow code from parsing to MCP responses.</span></a>
</div>
