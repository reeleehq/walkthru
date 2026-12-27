"""Optional, isolated port implementations — the firewall's outer ring.

Each adapter implements one or more :mod:`walkthru.ports` against a concrete tool (Playwright,
OBS/ffmpeg, WhisperX, Piper, ...). Adapters depend on ports, **never the reverse**, and
the core never imports anything from here. Each adapter's heavy dependency is an *optional* extra,
so installing walkthru's core pulls in no vendor SDK.

Implemented so far: :mod:`walkthru.adapters.export` (the frozen-JSON ``RenderTarget``, WebVTT and
SRT captions), :mod:`walkthru.adapters.playwright` (``CommandPlayer``, ``ElementLocator``,
``Recorder``, ``ReadinessWaiter`` and ``CueRenderer`` for a web page), :mod:`walkthru.adapters.gif`
and :mod:`walkthru.adapters.guide` (two more ``RenderTarget`` classes) and :mod:`walkthru.adapters.synth`
(a ``Synthesizer``). No ``ActionRecorder`` or ``Transcriber`` yet. See ``PLAN.md`` §3.4.
"""
