#!/usr/bin/env bash
# On the Colab VM: vLLM and the eval client in separate Python 3.12 venvs, then the pinned model.
# The client gets the same versions as uv.lock; vLLM's version is printed and recorded.
set -euxo pipefail
cd /content
pip install -q uv
uv venv -q -p 3.12 --allow-existing venvs/client
uv pip install -q --python venvs/client/bin/python transformers==5.27.1 tokenizers==0.23.3 huggingface-hub==2.8.0 \
  jinja2==3.1.6 sentry-sdk==3.1.0 httpx==0.29.0
venvs/client/bin/python -c "from huggingface_hub import snapshot_download as s; print(s('Qwen/Qwen3-1.7B', revision='70d244cc86ccca08cf5af4e1e306ecf908b1ad5e'))"
uv venv -q -p 3.12 --allow-existing venvs/vllm
uv pip install -q --python venvs/vllm/bin/python vllm==0.35.0
venvs/vllm/bin/python -c "import vllm, torch; print('VERSIONS vllm', vllm.__version__, 'torch', torch.__version__, 'cuda ok', torch.cuda.is_available())"
echo SETUP_DONE
