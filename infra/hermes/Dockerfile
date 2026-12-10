# Custom Hermes image: upstream agent + Scrapling scraping stack + fastembed.
# The scrapling skill (infra/hermes/skills/scrapling) is documentation only
# unless the package and its browsers are installed, which this layer does.
# fastembed provides local 384-dim embeddings (BAAI/bge-small-en-v1.5) for the
# knowledge base (scripts/knowledge_embed.sh); no external embedding API needed.
# The upstream venv is uv-managed and ships no pip, so install via uv.
FROM nousresearch/hermes-agent:latest

COPY --from=ghcr.io/astral-sh/uv:latest /uv /uvx /bin/
USER root
RUN uv pip install --python /opt/hermes/.venv/bin/python --no-cache "scrapling[all]" fastembed exa-py \
    && /opt/hermes/.venv/bin/scrapling install
