"""Embed knowledge chunks lacking embeddings; emit UPDATE SQL.

Runs inside the Hermes container (fastembed is baked into the custom image,
see infra/hermes/Dockerfile). Input: /tmp/chunks.json, a JSON array of
{"id": uuid, "content": text} exported by scripts/knowledge_embed.sh.
Output: /tmp/embed_updates.sql with one UPDATE per chunk (384-dim vectors,
model BAAI/bge-small-en-v1.5, matching knowledge_chunks.embedding VECTOR(384)).
"""

import json

from fastembed import TextEmbedding

MODEL = "BAAI/bge-small-en-v1.5"


def main() -> None:
    chunks = json.load(open("/tmp/chunks.json"))
    if not chunks:
        print("no chunks to embed")
        open("/tmp/embed_updates.sql", "w").write("")
        return
    model = TextEmbedding(model_name=MODEL)
    vecs = list(model.embed([c["content"] for c in chunks]))
    out = []
    for chunk, vec in zip(chunks, vecs):
        vector = "[" + ",".join(f"{x:.6f}" for x in vec) + "]"
        out.append(
            f"UPDATE knowledge_chunks SET embedding = '{vector}'::vector "
            f"WHERE id = '{chunk['id']}';"
        )
    open("/tmp/embed_updates.sql", "w").write("\n".join(out) + "\n")
    print(f"wrote {len(out)} updates, dim={len(vecs[0])}")


if __name__ == "__main__":
    main()
