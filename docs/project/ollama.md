# Ollama local

Use apenas pesos instalados com autorização, licença revisada para o uso pretendido
e digest registrado. O cliente não baixa modelos. Desative a nuvem no servidor
com OLLAMA_NO_CLOUD=1 e isole a saída de rede. Restrinja o serviço à interface
local ou à rede interna do worker. Não publique a porta do contêiner.

Set AF_LOCAL_MODEL to the exact installed tag and AF_LOCAL_DIGEST to its reviewed
64-character digest. Run uv run python -m scripts.check_ollama. Record runtime,
digest and latency. A loopback protocol test is insufficient for inference acceptance.

Reserve memory for the weights, runtime and context cache. Start with one request
at a time. Check the installed size in the inventory and measure peak RAM or VRAM
under the intended context and parallelism before accepting the host.

See [inventory](https://docs.ollama.com/api/tags), [chat](https://docs.ollama.com/api/chat),
[streaming](https://docs.ollama.com/api/streaming) and [memory and offline settings](https://docs.ollama.com/faq).
