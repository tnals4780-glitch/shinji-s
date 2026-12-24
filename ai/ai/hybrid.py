"""승인된 검색 범위 안에서만 단계 벡터를 비교한다. DB 연결은 모델 호출 전에 반환한다."""
import hashlib
import logging
import math
import os

from ai.llm.local import LocalModelError, OllamaClient

MODEL = "qwen3-embedding:0.6b"
MIN_SCORE = 0.55
MIN_SINGLE = 0.33
MIN_GAP = 0.05
BATCH = 16
# 질문은 CPU로 계산한다. GPU 메모리가 작으면(8GB) 임베딩 모델을 올릴 때마다 답변 모델이 내려가 답이 20초 넘게 늦어진다.
# 단계는 처음 한 번만 계산하고, 길면 CPU로는 너무 오래 걸려 기본 설정(GPU)을 쓴다.
QUESTION_OPTIONS = {"num_gpu": 0, "num_ctx": 2048}


def _unit(vector):
    if not isinstance(vector, list) or not vector or any(type(x) not in (float, int) for x in vector):
        raise ValueError("invalid embedding")
    norm = math.hypot(*vector)
    if not norm or not math.isfinite(norm):
        raise ValueError("invalid norm")
    return [x / norm for x in vector]


class Hybrid:
    def __init__(self, connect):
        self.connect = connect
        self.mode = "keyword"

    def _embed(self, inputs, options=None):
        response = self.client._send("POST", "/api/embed", timeout=90, json={
            "model": MODEL, "input": inputs, "truncate": False, "options": options or {},
        }).json()
        vectors = response["embeddings"]
        if not isinstance(vectors, list) or len(vectors) != len(inputs):
            raise ValueError("invalid batch")
        return [_unit(v) for v in vectors]

    def _scores(self, question, steps):
        port = os.getenv("WISYNC_EMBED_PORT", "11434")
        self.client = OllamaClient(port=int(port), model=MODEL)
        models = self.client._send("GET", "/api/tags", timeout=5).json()["models"]
        digest = next((m["digest"] for m in models if m["name"] == MODEL), None)
        if not digest:
            raise ValueError("missing embedding model")
        query, = self._embed([question], QUESTION_OPTIONS)
        # 본문 수정, 단계 순서 변경, 모델 교체 시 기존 벡터를 잘못 재사용하지 않는다.
        texts = {(s.document["manual_id"], s.number): s.text for s in steps}
        hashes = {k: hashlib.sha256(t.encode()).hexdigest() for k, t in texts.items()}
        with self.connect() as db:
            cached = db.execute("""
                SELECT manual_id, step_no, text_hash, embedding FROM wisync_server.step_embeddings
                WHERE manual_id = ANY(%s) AND model_digest = %s""",
                (list({k[0] for k in texts}), digest)).fetchall()
        vectors = {}
        for row in cached:
            key = row["manual_id"], row["step_no"]
            if hashes.get(key) == row["text_hash"] and len(row["embedding"]) == len(query):
                vectors[key] = _unit(row["embedding"])
        missing = [k for k in texts if k not in vectors]
        for start in range(0, len(missing), BATCH):
            keys = missing[start:start + BATCH]
            batch = self._embed([texts[k] for k in keys])
            if any(len(v) != len(query) for v in batch):
                raise ValueError("inconsistent dimensions")
            vectors.update(zip(keys, batch))
            with self.connect() as db:
                with db.cursor() as cursor:
                    cursor.executemany("""
                        INSERT INTO wisync_server.step_embeddings
                        (manual_id, step_no, text_hash, model_digest, embedding) VALUES (%s,%s,%s,%s,%s)
                        ON CONFLICT (manual_id, step_no) DO UPDATE SET
                        text_hash=excluded.text_hash, model_digest=excluded.model_digest,
                        embedding=excluded.embedding""", [(*k, hashes[k], digest, vectors[k]) for k in keys])
        return [sum(a*b for a, b in zip(query, vectors[k])) for k in texts]

    def rank(self, question, candidates, lexical, *, allow_single=False):
        if not candidates:
            return lexical
        try:
            scores = self._scores(question, candidates)
        except (LocalModelError, ValueError, KeyError, TypeError, OverflowError) as exc:
            logging.warning("임베딩 사용 불가, 키워드 검색 유지 (%s)", type(exc).__name__)
            self.mode = "keyword_fallback"
            return lexical
        self.mode = "hybrid"
        ordered = sorted(zip(scores, candidates), key=lambda p: -p[0])
        semantic = [step for score, step in ordered if score >= MIN_SCORE][:5]
        # 표현이 전혀 다를 때는 두 번째 후보와 차이가 뚜렷한 1위만 추가한다.
        if (allow_single and not lexical and not semantic and ordered[0][0] >= MIN_SINGLE
                and (len(ordered) == 1 or ordered[0][0] - ordered[1][0] >= MIN_GAP)):
            semantic = [ordered[0][1]]
        # Reciprocal rank fusion. 같은 순위라면 정확한 낱말이 일치한 단계를 앞에 둔다.
        weights, items = {}, {}
        for ranked in (lexical, semantic):
            for rank, step in enumerate(ranked, 1):
                key = step.document["manual_id"], step.number
                items[key] = step
                weights[key] = weights.get(key, 0) + 1 / (60 + rank)
        return [items[k] for k in sorted(items, key=weights.get, reverse=True)]
